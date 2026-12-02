import csv
import os
import argparse
import sys
from collections import defaultdict

try:
    from ortools.linear_solver import pywraplp
except ImportError:
    print("Error: 'ortools' is required. Please run with a Python environment that has ortools (e.g., /usr/bin/python3).", file=sys.stderr)
    sys.exit(1)

def main():
    parser = argparse.ArgumentParser(description="Assign administrators to papers using OR-Tools.")
    parser.add_argument("--prefix", default="asplos27-sep", help="Conference prefix (default: asplos27-sep)")
    parser.add_argument("--scores", default="data/paper-reviewer-combined-scores.csv", help="Combined scores CSV (default: data/paper-reviewer-combined-scores.csv)")
    parser.add_argument("--conflicts", default=None, help="Path to PC conflicts CSV file (default: data/from-hotcrp/<prefix>-pcconflicts.csv)")
    parser.add_argument("--output", default=None, help="Output administrator tag assignments CSV file (default: data/to-hotcrp/<prefix>-administrator-tags.csv)")
    args = parser.parse_args()

    prefix = args.prefix
    scores_file = args.scores
    conflicts_file = args.conflicts or f"data/from-hotcrp/{prefix}-pcconflicts.csv"
    output_file = args.output or f"data/to-hotcrp/{prefix}-administrator-tags.csv"

    admin_tags = {
        'steveblackburn@google.com': '~~admin_steve',
        'ada@cc.gatech.edu': '~~admin_ada',
        'abhishek.b@princeton.edu': '~~admin_abhishek'
    }
    admins = list(admin_tags.keys())

    # Load conflicts from pcconflicts.csv
    chair_conflicts = set() # (paper, email)
    if os.path.exists(conflicts_file):
        print(f"Reading conflicts from {conflicts_file}")
        with open(conflicts_file, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row['paper'].strip()
                email = row['email'].strip().lower()
                chair_conflicts.add((paper, email))
        print(f"Loaded {len(chair_conflicts)} conflicts from {conflicts_file}.")
    else:
        print(f"Warning: Conflicts file not found: {conflicts_file}")

    # Read scores
    scores = {}
    papers = set()
    try:
        print(f"Reading combined scores from {scores_file}")
        with open(scores_file, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row['paper'].strip()
                reviewer = row['reviewer'].strip()
                score = float(row['score'])
                papers.add(paper)
                scores[(paper, reviewer)] = score
    except FileNotFoundError:
        print(f"Error: Scores file not found: {scores_file}")
        return

    print(f"Loaded scores for {len(papers)} papers.")

    # Solver
    solver = pywraplp.Solver.CreateSolver('SCIP')
    if not solver:
        print("Solver failed to initialize")
        return

    x = {}
    unassignable_papers = []

    for p in sorted(papers, key=int):
        has_admin = False
        for a in admins:
            if (p, a.lower()) in chair_conflicts:
                continue
            # Only create variable if score > 0 (0 means conflict)
            if scores.get((p, a), 0.0) > 0:
                x[(p, a)] = solver.BoolVar(f'x_{p}_{a}')
                has_admin = True
        if not has_admin:
            unassignable_papers.append(p)
            print(f"Warning: Paper {p} has no non-conflicted administrators!")

    print(f"Created {len(x)} variables.")
    # Fallback admin for papers where all admins are conflicted
    fallback_admin = 'steveblackburn@google.com'
    if unassignable_papers:
        print(f"Assigning {len(unassignable_papers)} fully-conflicted paper(s) to fallback admin {fallback_admin}: {', '.join(unassignable_papers)}")

    assignable_papers = [p for p in papers if p not in unassignable_papers]

    # Constraints
    # 1. Each assignable paper gets exactly 1 administrator
    for p in assignable_papers:
        vars_for_paper = [x[(p, a)] for a in admins if (p, a) in x]
        solver.Add(sum(vars_for_paper) == 1)

    # 2. Load balance: Equal (+/- 1) across administrators for assignable papers
    total_assignable = len(assignable_papers)
    min_load = total_assignable // len(admins)
    max_load = min_load + (1 if total_assignable % len(admins) != 0 else 0)

    print(f"Target load per admin (assignable papers): {min_load} to {max_load}")

    for a in admins:
        vars_for_admin = [x[(p, a)] for p in assignable_papers if (p, a) in x]
        solver.Add(sum(vars_for_admin) >= min_load)
        solver.Add(sum(vars_for_admin) <= max_load)

    # Objective: Maximize total score
    objective = solver.Objective()
    for (p, a), var in x.items():
        score = scores.get((p, a), 0.0)
        objective.SetCoefficient(var, score)
    objective.SetMaximization()

    print("Solving...")
    status = solver.Solve()

    if status == pywraplp.Solver.OPTIMAL:
        print("Solution found!")
        print(f"Total objective score: {objective.Value():.2f}")
        
        # Write output
        os.makedirs(os.path.dirname(output_file), exist_ok=True)
        print(f"Writing administrator tag assignments to {output_file}")
        admin_counts = defaultdict(int)
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'tag', 'tag_value'])
            # Clear existing admin tags first
            for tag in admin_tags.values():
                writer.writerow(['all', 'cleartag', tag, ''])

            for p in sorted(papers, key=int):
                if p in unassignable_papers:
                    writer.writerow([p, 'tag', admin_tags[fallback_admin], ''])
                    admin_counts[fallback_admin] += 1
                else:
                    for a in admins:
                        if (p, a) in x and x[(p, a)].solution_value() > 0.5:
                            writer.writerow([p, 'tag', admin_tags[a], ''])
                            admin_counts[a] += 1
                        
        # Print stats
        print("\nAssignment Stats:")
        for a in admins:
            print(f"  {a} ({admin_tags[a]}): {admin_counts[a]} papers")
    else:
        print("No optimal solution found. Problem may be infeasible due to conflicts or load constraints.")

if __name__ == "__main__":
    main()
