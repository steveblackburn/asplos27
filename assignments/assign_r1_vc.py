import argparse
import collections
import csv
import os
import re
from ortools.linear_solver import pywraplp
import yaml

def parse_metareviewers(txt_file):
    paper_to_meta = {}
    current_paper = None
    current_reviewer = None
    is_meta = False
    
    if not os.path.exists(txt_file):
        print(f"Error: Reviews text file not found: {txt_file}")
        return paper_to_meta
        
    with open(txt_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        paper_match = re.search(r"Paper #(\d+)", line)
        if paper_match:
            current_paper = paper_match.group(1)
            current_reviewer = None
            is_meta = False
            
        review_match = re.search(r"Review.*\[(M|MF)\]", line)
        if review_match:
            is_meta = True
            
        if line.startswith("* Reviewer:"):
            email_match = re.search(r"<([^>]+)>", line)
            if email_match:
                current_reviewer = email_match.group(1).strip()
            else:
                parts = line.split()
                if parts:
                    current_reviewer = parts[-1].strip()
            if is_meta and current_paper and current_reviewer:
                paper_to_meta[current_paper] = current_reviewer
                is_meta = False
        i += 1
    return paper_to_meta

def main():
    parser = argparse.ArgumentParser(description="Re-optimize R1 Vice Chair (Metareviewer) assignments.")
    parser.add_argument("--prefix", default="asplos27-apr", help="Conference prefix")
    parser.add_argument("--r1-advance", default="data/from-hotcrp/asplos27-apr-r1-advance.csv", help="R1 advanced papers CSV")
    parser.add_argument("--rr-reviews-txt", default="data/from-hotcrp/asplos27-apr-reviews-20260519.txt", help="Self-scored reviews text dump file")
    parser.add_argument("--scores", default="data/paper-reviewer-combined-scores.csv", help="Combined scores CSV")
    parser.add_argument("--pcinfo", default="data/from-hotcrp/asplos27-apr-pcinfo-rr.csv", help="PC info CSV")
    parser.add_argument("--output", default="data/to-hotcrp/asplos27-apr-r1-vc-assignments-redo.csv", help="Output HotCRP VC assignments CSV")
    args = parser.parse_args()

    # 1. Read PC info to map emails to names
    print(f"Reading PC info from {args.pcinfo}")
    email_to_name = {}
    try:
        with open(args.pcinfo, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row['email']
                given = row.get('given_name', '')
                family = row.get('family_name', '')
                if email:
                    email_to_name[email] = f"{given} {family}".strip()
    except FileNotFoundError:
        print(f"Warning: PC info file not found: {args.pcinfo}")

    # 2. Load R1 advanced papers
    print(f"Reading R1 advanced papers from {args.r1_advance}")
    r1_papers = set()
    try:
        with open(args.r1_advance, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                r1_papers.add(row['ID'])
    except FileNotFoundError:
        print(f"Error: R1 advance papers file not found: {args.r1_advance}")
        return

    # 3. Discover original metareviewers from text reviews dump
    original_meta = parse_metareviewers(args.rr_reviews_txt)
    if not original_meta:
        print("Error: No metareviewers parsed. Exiting.")
        return
        
    print(f"Parsed {len(original_meta)} meta-reviewer assignments from {args.rr_reviews_txt}")
    
    # Filter original meta-reviewer assignments for R1 advanced papers
    r1_initial_assignments = {}
    vc_initial_counts = collections.Counter()
    for paper in r1_papers:
        meta = original_meta.get(paper)
        if meta:
            r1_initial_assignments[paper] = meta
            vc_initial_counts[meta] += 1
        else:
            print(f"Warning: Paper {paper} has no meta-reviewer assigned in reviews txt!")

    vc_emails = sorted(list(set(r1_initial_assignments.values())))
    print(f"Discovered {len(vc_emails)} active Vice Chair members.")

    # 4. Read combined affinity scores
    print(f"Reading combined scores from {args.scores}")
    scores = {}
    try:
        with open(args.scores, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row['paper']
                reviewer = row['reviewer']
                score = float(row['score'])
                if paper in r1_papers and reviewer in vc_emails:
                    scores[(paper, reviewer)] = score
    except FileNotFoundError:
        print(f"Error: Combined scores file not found: {args.scores}")
        return

    # 5. Setup OR-Tools SCIP Solver
    solver = pywraplp.Solver.CreateSolver('SCIP')
    if not solver:
        print("Error: Solver failed to initialize.")
        return

    # Decision Variables
    y = {}
    for paper in r1_papers:
        for vc in vc_emails:
            # Only create variable if score > 0 (treating 0 as conflict)
            if scores.get((paper, vc), 0.0) > 0:
                y[(paper, vc)] = solver.BoolVar(f'y_{paper}_{vc}')

    # Enforce pre-assigned VC assignments if they are fixed
    # 6. Add Constraints
    # a. Each paper gets exactly 1 VC member
    for paper in r1_papers:
        vars_for_paper = [y[(paper, vc)] for vc in vc_emails if (paper, vc) in y]
        solver.Add(sum(vars_for_paper) == 1)

    # b. VC workload rules
    print("\nApplying VC workload constraints:")
    for vc in vc_emails:
        init_load = vc_initial_counts[vc]
        vars_for_vc = [y[(paper, vc)] for paper in r1_papers if (paper, vc) in y]
        
        name = email_to_name.get(vc, vc)
        
        if init_load > 7:
            # Shed down to 6 or 7, and can ONLY keep original papers (no gaining new ones!)
            print(f"  {name} ({vc}): over-subscribed ({init_load} papers). Capping workload between 6 and 7. Cannot gain new papers.")
            solver.Add(sum(vars_for_vc) >= 6)
            solver.Add(sum(vars_for_vc) <= 7)
            for paper in r1_papers:
                if r1_initial_assignments.get(paper) != vc:
                    if (paper, vc) in y:
                        solver.Add(y[(paper, vc)] == 0)
        else:
            # Under-subscribed or exactly 7: must keep ALL of their original papers!
            print(f"  {name} ({vc}): <= 7 papers originally ({init_load} papers). Locking all original assignments.")
            for paper in r1_papers:
                if r1_initial_assignments.get(paper) == vc:
                    if (paper, vc) in y:
                        solver.Add(y[(paper, vc)] == 1)
                    else:
                        print(f"  Warning: Original assignment ({paper}, {vc}) has 0 score or conflict! Cannot lock.")
            if init_load == 7:
                solver.Add(sum(vars_for_vc) == 7)
            else:
                solver.Add(sum(vars_for_vc) >= 6)
                solver.Add(sum(vars_for_vc) <= 7)

    # 7. Objective Function: Maximize total reviewing score
    objective = solver.Objective()
    for (paper, vc), var in y.items():
        score = scores.get((paper, vc), 0.0)
        objective.SetCoefficient(var, score)
    objective.SetMaximization()

    # 8. Solve
    print("\nSolving VC assignments...")
    status = solver.Solve()

    if status == pywraplp.Solver.OPTIMAL or status == pywraplp.Solver.FEASIBLE:
        status_str = "OPTIMAL" if status == pywraplp.Solver.OPTIMAL else "FEASIBLE"
        print(f"Solution found! Status: {status_str}")
        print(f"Total objective score: {objective.Value():.4f}")

        # Write output deltas
        os.makedirs(os.path.dirname(args.output), exist_ok=True)
        print(f"Writing VC assignments to {args.output}")
        with open(args.output, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'email', 'round'])
            for paper in sorted(list(r1_papers), key=int):
                v_init = r1_initial_assignments.get(paper)
                v_final = None
                for vc in vc_emails:
                    if (paper, vc) in y and y[(paper, vc)].solution_value() > 0.5:
                        v_final = vc
                        break
                if v_init != v_final:
                    if v_final:
                        # Clear the new VC's RR review from round RR
                        writer.writerow([paper, 'clearreview', v_final, 'RR'])
                        # Do the meta assignment to round M
                        writer.writerow([paper, 'meta', v_final, 'M'])

        # 9. Post-solve validation and print stats
        final_vc_counts = collections.Counter()
        changed_count = 0
        
        print("\nRe-assignment Workload Stats:")
        print(f"{'VC Name':<30} {'VC Email':<35} {'Initial Load':<14} {'Final Load':<10} {'Shed/Gained'}")
        print("-" * 95)
        for vc in sorted(vc_emails, key=lambda x: email_to_name.get(x, x)):
            assigned_papers = [p for p in r1_papers if (p, vc) in y and y[(p, vc)].solution_value() > 0.5]
            final_load = len(assigned_papers)
            init_load = vc_initial_counts[vc]
            diff = final_load - init_load
            diff_str = f"+{diff}" if diff > 0 else (str(diff) if diff < 0 else "0")
            
            name = email_to_name.get(vc, vc)
            print(f"{name:<30} {vc:<35} {init_load:<14} {final_load:<10} {diff_str}")
            
            # Check how many assignments changed for this VC
            original_set = {p for p, v in r1_initial_assignments.items() if v == vc}
            final_set = set(assigned_papers)
            shed_papers = original_set - final_set
            gained_papers = final_set - original_set
            if shed_papers or gained_papers:
                changed_count += len(gained_papers)
                
        print("-" * 95)
        print(f"Total assignments reallocated: {changed_count}")

    else:
        print(f"Error: Solver failed with status {status}")

if __name__ == '__main__':
    main()
