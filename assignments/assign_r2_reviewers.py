import csv
import os
import argparse
import re
import yaml
from collections import defaultdict, Counter
from ortools.linear_solver import pywraplp

def load_pc_erc(pcinfo_path):
    """
    Loads PC and ERC members from pcinfo CSV file.
    Returns:
    - pc_emails: set of PC member emails
    - erc_emails: set of ERC member emails
    - reviewer_names: dict mapping email to (given_name, family_name)
    """
    pc_emails = set()
    erc_emails = set()
    reviewer_names = {}
    if not os.path.exists(pcinfo_path):
        print(f"Error: PC info file not found at {pcinfo_path}")
        return pc_emails, erc_emails, reviewer_names

    with open(pcinfo_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            email = row.get("email", "").strip()
            tags = row.get("tags", "").strip().split()
            given_name = row.get("given_name", "").strip()
            family_name = row.get("family_name", "").strip()
            if not email:
                continue
            if 'pc-full' in tags:
                pc_emails.add(email)
            elif 'erc' in tags:
                erc_emails.add(email)
            reviewer_names[email] = (given_name, family_name)
    return pc_emails, erc_emails, reviewer_names

def load_r1_assignments(assignments_path):
    """
    Loads R1 reviewer assignment counts from HotCRP pcassignments CSV.
    Returns:
    - assignment_counts: dict mapping email to number of R1 primary review assignments
    """
    assignment_counts = defaultdict(int)
    if not os.path.exists(assignments_path):
        print(f"Error: Assignments file not found at {assignments_path}")
        return assignment_counts

    # First pass: find which papers have R1 assignments
    papers_with_r1 = set()
    with open(assignments_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            action = row.get("action", "").strip()
            paper = row.get("paper", "").strip()
            round_val = row.get("round", "").strip()
            if action == 'primaryreview' and round_val == 'R1' and paper:
                papers_with_r1.add(paper)

    with open(assignments_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            action = row.get("action", "").strip()
            round_val = row.get("round", "").strip()
            email = row.get("email", "").strip()
            paper = row.get("paper", "").strip()
            
            if action == 'primaryreview' and email and paper:
                # If paper has R1 assignments, only load R1. Otherwise load RR.
                target_round = 'R1' if paper in papers_with_r1 else 'RR'
                if round_val == target_round:
                    assignment_counts[email] += 1
    return assignment_counts

def print_histogram(counts, total_members, label):
    print(f"\nHistogram of R1 assignments for {label} (Total: {total_members}):")
    if total_members == 0:
        print("  No members.")
        return
    
    hist = Counter(counts.values())
    max_key = max(hist.keys()) if hist else 0
    for i in range(max_key + 1):
        count = hist[i]
        pct = (count / total_members) * 100
        print(f"  {i} assignments: {count:4d} reviewers ({pct:6.2f}%)")

def load_r1_and_r2_assignments(assignments_path):
    """
    Loads R1 and R2 assignments from the CSV.
    Returns:
    - r1_assignments: dict mapping paper ID to a set of reviewer emails (for R1)
    - r2_assignments: dict mapping paper ID to a set of reviewer emails (for R2)
    """
    r1_assignments = defaultdict(set)
    r2_assignments = defaultdict(set)
    if not os.path.exists(assignments_path):
        print(f"Error: Assignments file not found at {assignments_path}")
        return r1_assignments, r2_assignments

    # First pass: find which papers have R1 assignments
    papers_with_r1 = set()
    with open(assignments_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            action = row.get("action", "").strip()
            paper = row.get("paper", "").strip()
            round_val = row.get("round", "").strip()
            if action == 'primaryreview' and round_val == 'R1' and paper:
                papers_with_r1.add(paper)

    with open(assignments_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            action = row.get("action", "").strip()
            paper = row.get("paper", "").strip()
            email = row.get("email", "").strip()
            round_val = row.get("round", "").strip()
            
            if not paper or not email:
                continue
            
            if action == 'primaryreview':
                target_round = 'R1' if paper in papers_with_r1 else 'RR'
                if round_val == target_round:
                    r1_assignments[paper].add(email)
                elif round_val == 'R2':
                    r2_assignments[paper].add(email)
    return r1_assignments, r2_assignments

def load_completed_reviews(reviews_path):
    """
    Loads completed R1 and RR reviews from the CSV.
    Returns:
    - completed_expertise: dict mapping paper ID to a list of (email, expertise)
    - completed_confidence: dict mapping paper ID to a list of (email, confidence)
    - completed_emails: dict mapping paper ID to a set of reviewer emails
    """
    completed_expertise = defaultdict(list)
    completed_confidence = defaultdict(list)
    completed_emails = defaultdict(set)
    if not os.path.exists(reviews_path):
        print(f"Error: Reviews file not found at {reviews_path}")
        return completed_expertise, completed_confidence, completed_emails

    with open(reviews_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper = row.get("paper", "").strip()
            email = row.get("email", "").strip()
            
            # A review is submitted if either R1 score (Overall Merit) or RR score (Overall Strong ASPLOS paper) is present
            overall_merit = row.get("Overall Merit", "").strip() or row.get("Overall Strong ASPLOS paper", "").strip()
            expertise_str = row.get("Reviewer expertise", "").strip()
            # Confidence is stored in 'Reviewer confidence' for R1 and 'Confidence' for RR
            confidence_str = row.get("Reviewer confidence", "").strip() or row.get("Confidence", "").strip()
            
            if not paper or not email:
                continue

            if overall_merit:
                try:
                    expertise = int(expertise_str)
                except ValueError:
                    expertise = None
                
                try:
                    confidence = int(confidence_str)
                except ValueError:
                    confidence = None

                if expertise is not None:
                    completed_expertise[paper].append((email, expertise))
                if confidence is not None:
                    completed_confidence[paper].append((email, confidence))
                
                completed_emails[paper].add(email)
    return completed_expertise, completed_confidence, completed_emails

def load_reviewer_limits(constraints_path):
    """
    Loads reviewer assignment limits from constraints.yaml.
    """
    if not os.path.exists(constraints_path):
        print(f"Warning: Constraints file not found at {constraints_path}")
        return {}
    try:
        with open(constraints_path, 'r') as f:
            config = yaml.safe_load(f)
            return config.get('reviewer_limits', {})
    except Exception as e:
        print(f"Error reading constraints file: {e}")
        return {}

def load_conflicts(conflicts_path):
    """
    Loads conflicts from the HotCRP conflicts CSV export.
    Returns a set of (paper, email) pairs.
    """
    conflicts = set()
    if not os.path.exists(conflicts_path):
        print(f"Warning: Conflicts file not found at {conflicts_path}")
        return conflicts
    try:
        with open(conflicts_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row.get("paper", "").strip()
                email = row.get("email", "").strip()
                if paper and email:
                    conflicts.add((paper, email))
    except Exception as e:
        print(f"Error reading conflicts file: {e}")
    return conflicts

def load_rr_high_expertise(reviews_path, r1_assignments):
    """
    Loads RR reviews with expertise >= 3 where the reviewer is not assigned in R1.
    Returns a set of (paper, email) pairs.
    """
    rr_high_expertise = set()
    if not os.path.exists(reviews_path):
        print(f"Warning: Reviews file not found at {reviews_path}")
        return rr_high_expertise
    try:
        with open(reviews_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row.get("paper", "").strip()
                email = row.get("email", "").strip()
                overall_merit = row.get("Overall Merit", "").strip()
                expertise_str = row.get("Reviewer expertise", "").strip()
                
                if not paper or not email:
                    continue
                    
                # If Overall Merit is empty, it is an RR review
                if not overall_merit:
                    try:
                        expertise = int(expertise_str)
                    except ValueError:
                        expertise = 0
                        
                    if expertise >= 3:
                        if email not in r1_assignments.get(paper, set()):
                            rr_high_expertise.add((paper, email))
    except Exception as e:
        print(f"Error reading reviews for RR high expertise: {e}")
    return rr_high_expertise

def load_rr_low_expertise(reviews_path):
    """
    Loads RR reviews with expertise score of 1 or 2.
    Returns a set of (paper, email) pairs.
    """
    rr_low_expertise = set()
    if not os.path.exists(reviews_path):
        print(f"Warning: Reviews file not found at {reviews_path}")
        return rr_low_expertise
    try:
        with open(reviews_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row.get("paper", "").strip()
                email = row.get("email", "").strip()
                overall_merit = row.get("Overall Merit", "").strip()
                expertise_str = row.get("Reviewer expertise", "").strip()
                
                if not paper or not email:
                    continue
                    
                # If Overall Merit is empty, it is an RR review
                if not overall_merit:
                    try:
                        expertise = int(expertise_str)
                    except ValueError:
                        expertise = 0
                        
                    if expertise in (1, 2):
                        rr_low_expertise.add((paper, email))
    except Exception as e:
        print(f"Error reading reviews for RR low expertise: {e}")
    return rr_low_expertise

def load_scores(scores_path):
    """
    Loads paper-reviewer combined scores.
    Returns a dict mapping (paper, reviewer) to float score.
    """
    scores = {}
    if not os.path.exists(scores_path):
        print(f"Warning: Combined scores file not found at {scores_path}")
        return scores
    try:
        with open(scores_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row.get("paper", "").strip()
                reviewer = row.get("reviewer", "").strip()
                score_str = row.get("score", "").strip()
                try:
                    score = float(score_str)
                except ValueError:
                    score = 0.0
                if paper and reviewer:
                    scores[(paper, reviewer)] = score
    except Exception as e:
        print(f"Error reading combined scores: {e}")
    return scores

def solve_assignments(papers_needing_r2, pc_emails, erc_emails, reviewer_limits, r1_assignments, r2_assignments, conflicts, rr_high_expertise, rr_low_expertise, scores):
    """
    Sets up and solves the R2 reviewer assignment problem using OR-Tools.
    """
    solver = pywraplp.Solver.CreateSolver('SCIP')
    if not solver:
        print("Error: OR-Tools solver SCIP could not be created.")
        return {}

    # Define variables: y[paper, reviewer]
    y = {}
    
    # Calculate reviewer load capacities (remaining allowed reviews)
    reviewer_capacity = {}
    all_reviewers = pc_emails | erc_emails
    
    # Calculate current assignments for each reviewer (R1 + existing R2)
    current_reviews = defaultdict(int)
    for paper, reviewers in r1_assignments.items():
        for r in reviewers:
            current_reviews[r] += 1
    for paper, reviewers in r2_assignments.items():
        for r in reviewers:
            current_reviews[r] += 1
            
    for r in all_reviewers:
        if r in reviewer_limits:
            limit = reviewer_limits[r]
        elif r in pc_emails:
            limit = 5
        elif r in erc_emails:
            limit = 2
        else:
            limit = 0
            
        reviewer_capacity[r] = max(0, limit - current_reviews[r])

    # Variables and Constraints
    # Paper demand constraints: sum_{R} y[P, R] == N_new(P)
    obj_terms = []
    
    for paper, num_expert, num_confident, existing_r2, new_needed in papers_needing_r2:
        if new_needed == 0:
            continue
            
        # We need to assign `new_needed` reviewers to this paper
        paper_vars = []
        for r in all_reviewers:
            # Check if this reviewer is already assigned in R1 or R2
            if r in r1_assignments.get(paper, set()) or r in r2_assignments.get(paper, set()):
                continue
                
            # Check conflicts
            if (paper, r) in conflicts:
                continue
                
            # Check if the reviewer did a RR but had low expertise (1 or 2)
            if (paper, r) in rr_low_expertise:
                continue
                
            # Determine score/weight
            score = scores.get((paper, r), 0.0)
            
            # Check if it is a high priority RR reviewer
            is_priority = (paper, r) in rr_high_expertise
            
            weight = score + 10000.0 if is_priority else score
            
            # Create boolean variable
            var = solver.BoolVar(f"y_{paper}_{r}")
            y[(paper, r)] = var
            paper_vars.append(var)
            
            obj_terms.append(weight * var)
            
        # Add paper constraint
        solver.Add(solver.Sum(paper_vars) == new_needed)

    # Reviewer load constraints: sum_{P} y[P, R] <= capacity[R]
    reviewer_vars_dict = defaultdict(list)
    for (p, r), var in y.items():
        reviewer_vars_dict[r].append(var)
        
    for r in all_reviewers:
        capacity = reviewer_capacity[r]
        vars_list = reviewer_vars_dict[r]
        if vars_list:
            solver.Add(solver.Sum(vars_list) <= capacity)

    # Objective
    solver.Maximize(solver.Sum(obj_terms))
    
    # Solve
    status = solver.Solve()
    
    assignments_made = defaultdict(list)
    success = False
    if status == pywraplp.Solver.OPTIMAL or status == pywraplp.Solver.FEASIBLE:
        print(f"\nSolver found a solution (status={status}).")
        success = True
        # Extract solution
        for (p, r), var in y.items():
            if var.solution_value() > 0.5:
                assignments_made[p].append(r)
    else:
        print(f"\nSolver failed to find a solution (status={status}).")
        
    return assignments_made, success

def load_previous_suggestions(output_path):
    """
    Reads the previously generated assignments file to find all '~~r2-suggest-' tags assigned to papers.
    Returns a list of (paper, tag_name) tuples.
    """
    previous_suggestions = []
    if not os.path.exists(output_path):
        return previous_suggestions

    try:
        with open(output_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                action = row.get("action", "").strip()
                paper = row.get("paper", "").strip()
                tag = row.get("tag", "").strip()
                if action == 'tag' and tag.startswith('~~r2-suggest-') and paper:
                    previous_suggestions.append((paper, tag))
    except Exception as e:
        print(f"Warning: Could not read previous suggestions from {output_path}: {e}")
    return previous_suggestions

def save_likely_r2_assignments(output_path, assignments_made, reviewer_names, previous_suggestions):
    # Ensure directory exists
    dir_name = os.path.dirname(output_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)
        
    try:
        with open(output_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'tag', 'tag_value'])
            
            # First, write cleartag rows for all previous suggestions
            for paper, tag in previous_suggestions:
                writer.writerow([paper, 'cleartag', tag, ''])
            
            # Sort papers numerically
            sorted_papers = sorted(assignments_made.keys(), key=lambda p: int(p) if p.isdigit() else p)
            
            for paper in sorted_papers:
                reviewers = assignments_made[paper]
                for r in reviewers:
                    given_name, family_name = reviewer_names.get(r, ("Unknown", "Reviewer"))
                    first_clean = re.sub(r'[^a-zA-Z0-9]', '', given_name)
                    last_clean = re.sub(r'[^a-zA-Z0-9]', '', family_name)
                    tag_name = f"~~r2-suggest-{first_clean}-{last_clean}"
                    writer.writerow([paper, 'tag', tag_name, ''])
                    
        print(f"Successfully wrote likely R2 assignments to {output_path}")
    except Exception as e:
        print(f"Error writing to {output_path}: {e}")

def print_combined_histogram(emails, r1_counts, existing_r2_counts, new_r2_counts, label):
    total_members = len(emails)
    print(f"\nCombined Assignment Histogram for {label} (Total: {total_members}):")
    if total_members == 0:
        print("  No members.")
        return

    # Tally counts
    r1_tallies = []
    r2_tallies = []
    r1_r2_tallies = []

    for email in emails:
        r1 = r1_counts.get(email, 0)
        r2 = existing_r2_counts.get(email, 0) + new_r2_counts.get(email, 0)
        r1_tallies.append(r1)
        r2_tallies.append(r2)
        r1_r2_tallies.append(r1 + r2)

    hist_r1 = Counter(r1_tallies)
    hist_r2 = Counter(r2_tallies)
    hist_r1_r2 = Counter(r1_r2_tallies)

    max_val = max(max(hist_r1.keys(), default=0), max(hist_r2.keys(), default=0), max(hist_r1_r2.keys(), default=0))

    print(f"  {'Count':<6} {'R1 Reviewers':^20}   {'R2 Reviewers':^20}   {'R1+R2 Reviewers':^20}")
    print("  " + "-"*68)
    for i in range(max_val + 1):
        c_r1 = hist_r1[i]
        c_r2 = hist_r2[i]
        c_r1_r2 = hist_r1_r2[i]

        pct_r1 = (c_r1 / total_members) * 100
        pct_r2 = (c_r2 / total_members) * 100
        pct_r1_r2 = (c_r1_r2 / total_members) * 100

        str_r1 = f"{c_r1:3d} ({pct_r1:5.1f}%)"
        str_r2 = f"{c_r2:3d} ({pct_r2:5.1f}%)"
        str_r1_r2 = f"{c_r1_r2:3d} ({pct_r1_r2:5.1f}%)"

        print(f"  {i:<6} {str_r1:^20}   {str_r2:^20}   {str_r1_r2:^20}")

def save_likely_r2_unsubmits(unsubmit_path, assignments_made, r2_assignments, completed_emails):
    # Ensure directory exists
    dir_name = os.path.dirname(unsubmit_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)

    unsubmits = []
    
    # 1. Check existing R2 assignments
    for paper, reviewers in r2_assignments.items():
        for r in reviewers:
            if r in completed_emails.get(paper, set()):
                unsubmits.append((paper, r))

    # 2. Check new R2 assignments
    for paper, reviewers in assignments_made.items():
        for r in reviewers:
            if r in completed_emails.get(paper, set()):
                unsubmits.append((paper, r))

    # De-duplicate and sort by paper numerically
    unsubmits = sorted(list(set(unsubmits)), key=lambda x: (int(x[0]) if x[0].isdigit() else x[0], x[1]))

    try:
        with open(unsubmit_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'email'])
            for paper, email in unsubmits:
                writer.writerow([paper, 'unsubmitreview', email])
        print(f"Successfully wrote R2 unsubmit commands to {unsubmit_path}")
    except Exception as e:
        print(f"Error writing to {unsubmit_path}: {e}")

def save_real_r2_assignments(output_path, assignments_made, r2_assignments, completed_emails):
    # Ensure directory exists
    dir_name = os.path.dirname(output_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)

    rows = []
    
    # 1. Collect unsubmits (unsubmitreview)
    unsubmits = []
    for paper, reviewers in r2_assignments.items():
        for r in reviewers:
            if r in completed_emails.get(paper, set()):
                unsubmits.append((paper, r))
    for paper, reviewers in assignments_made.items():
        for r in reviewers:
            if r in completed_emails.get(paper, set()):
                unsubmits.append((paper, r))
    unsubmits = sorted(list(set(unsubmits)), key=lambda x: (int(x[0]) if x[0].isdigit() else x[0], x[1]))
    
    for paper, email in unsubmits:
        rows.append([paper, 'unsubmitreview', email, ''])

    # 2. Collect new R2 assignments (primaryreview)
    new_assignments = []
    for paper, reviewers in assignments_made.items():
        for r in reviewers:
            new_assignments.append((paper, r))
    new_assignments = sorted(new_assignments, key=lambda x: (int(x[0]) if x[0].isdigit() else x[0], x[1]))

    for paper, email in new_assignments:
        rows.append([paper, 'primaryreview', email, 'R2'])

    try:
        with open(output_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'email', 'round'])
            for row in rows:
                writer.writerow(row)
        print(f"Successfully wrote actual R2 assignments and unsubmits to {output_path}")
    except Exception as e:
        print(f"Error writing to {output_path}: {e}")

def main():
    parser = argparse.ArgumentParser(description="Run Round 2 reviewer assignments.")
    parser.add_argument(
        "--pcinfo",
        default="data/from-hotcrp/asplos27-apr-pcinfo.csv",
        help="Path to PC info CSV file (default: data/from-hotcrp/asplos27-apr-pcinfo.csv)"
    )
    parser.add_argument(
        "--assignments",
        default="../reviews/data/from-hotcrp/asplos27-apr-pcassignments.csv",
        help="Path to HotCRP assignments CSV file (default: ../reviews/data/from-hotcrp/asplos27-apr-pcassignments.csv)"
    )
    parser.add_argument(
        "--reviews",
        default="../reviews/data/from-hotcrp/asplos27-apr-reviews.csv",
        help="Path to reviews CSV file (default: ../reviews/data/from-hotcrp/asplos27-apr-reviews.csv)"
    )
    parser.add_argument(
        "--constraints",
        default="constraints.yaml",
        help="Path to constraints YAML file (default: constraints.yaml)"
    )
    parser.add_argument(
        "--conflicts",
        default="data/from-hotcrp/asplos27-apr-pcconflicts.csv",
        help="Path to HotCRP pcconflicts CSV file (default: data/from-hotcrp/asplos27-apr-pcconflicts.csv)"
    )
    parser.add_argument(
        "--scores",
        default="data/paper-reviewer-combined-scores.csv",
        help="Path to combined scores CSV file (default: data/paper-reviewer-combined-scores.csv)"
    )
    parser.add_argument(
        "--output",
        default="data/to-hotcrp/asplos27-apr-likely-r2-assignments.csv",
        help="Path to output tentative assignments CSV (default: data/to-hotcrp/asplos27-apr-likely-r2-assignments.csv)"
    )
    parser.add_argument(
        "--unsubmit",
        default="data/to-hotcrp/asplos27-apr-likely-r2-unsubmit.csv",
        help="Path to save R2 unsubmit CSV file (default: data/to-hotcrp/asplos27-apr-likely-r2-unsubmit.csv)"
    )
    parser.add_argument(
        "--real-assignments",
        default="data/to-hotcrp/asplos27-r2-assignments.csv",
        help="Path to save actual R2 assignments CSV including unsubmits (default: data/to-hotcrp/asplos27-r2-assignments.csv)"
    )
    parser.add_argument(
        "--include-incomplete",
        action="store_true",
        help="Make R2 assignments even for papers with outstanding R1 reviews, based on submitted reviews."
    )
    args = parser.parse_args()

    # Load PC/ERC members
    pc_emails, erc_emails, reviewer_names = load_pc_erc(args.pcinfo)
    
    # Load R1 assignments
    r1_counts = load_r1_assignments(args.assignments)

    # Initialize counts for all PC/ERC members (including 0 assignments)
    pc_counts = {email: r1_counts.get(email, 0) for email in pc_emails}
    erc_counts = {email: r1_counts.get(email, 0) for email in erc_emails}

    print("================================================================================")
    print("PC and ERC R1 Assignment Analysis")
    print("================================================================================")
    print_histogram(pc_counts, len(pc_emails), "PC Reviewers")
    print_histogram(erc_counts, len(erc_emails), "ERC Reviewers")
    print("================================================================================")

    # Grouped assignments
    r1_assignments, r2_assignments = load_r1_and_r2_assignments(args.assignments)
    
    # Find papers with actual R1 assignments (excluding papers with fallback RR assignments)
    papers_with_r1 = set()
    with open(args.assignments, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            action = row.get("action", "").strip()
            paper = row.get("paper", "").strip()
            round_val = row.get("round", "").strip()
            if action == 'primaryreview' and round_val == 'R1' and paper:
                papers_with_r1.add(paper)

    # Completed reviews
    completed_expertise, completed_confidence, completed_emails = load_completed_reviews(args.reviews)

    # Find completed papers
    completed_papers = []
    for paper, assigned_emails in r1_assignments.items():
        if assigned_emails:
            done_emails = completed_emails.get(paper, set())
            if assigned_emails.issubset(done_emails):
                completed_papers.append(paper)

    total_papers = len(r1_assignments)
    total_completed = len(completed_papers)

    # Papers to consider for R2 assignments
    if args.include_incomplete:
        # Consider all papers that have any R1 assignments
        papers_to_consider = [paper for paper, assigned in r1_assignments.items() if assigned]
    else:
        papers_to_consider = completed_papers

    new_needed_total = 0
    papers_needing_r2 = []

    for paper in papers_to_consider:
        exp_list = completed_expertise.get(paper, [])
        conf_list = completed_confidence.get(paper, [])
        
        num_expert = sum(1 for _, exp in exp_list if exp >= 3)
        num_confident = sum(1 for _, conf in conf_list if conf >= 3)
        
        # 1. R2 requirement based on expertise and confidence
        needs_r2_by_quality = (num_expert < 2 or num_confident < 2)
        if needs_r2_by_quality:
            needed_by_quality = 2 if num_expert == 0 else 1
        else:
            needed_by_quality = 0
            
        # 2. R1/R2 total count constraint: must have at least 3 R1 or R2 reviews
        actual_r1 = len(r1_assignments.get(paper, [])) if paper in papers_with_r1 else 0
        needed_by_min_count = max(0, 3 - actual_r1)
        
        # Overall target R2 assignments count for this paper
        needed_total = max(needed_by_quality, needed_by_min_count)
        
        if needed_total > 0:
            existing_r2 = len(r2_assignments.get(paper, []))
            new_needed = max(0, needed_total - existing_r2)
            
            new_needed_total += new_needed
            if new_needed > 0 or existing_r2 > 0:
                papers_needing_r2.append((paper, num_expert, num_confident, existing_r2, new_needed))

    total_existing_r2 = sum(len(revs) for revs in r2_assignments.values())
    papers_with_existing_r2 = sum(1 for revs in r2_assignments.values() if len(revs) > 0)
    total_r2_needed_completed = sum(existing_r2 + new_needed for _, _, _, existing_r2, new_needed in papers_needing_r2)

    print("\nR2 Assignment Analysis:")
    print(f"  Total papers in R1 assignments:        {total_papers}")
    print(f"  Papers with all R1 reviews completed:  {total_completed}")
    label = "Papers needing R2 reviews" if args.include_incomplete else "Completed papers needing R2 reviews"
    print(f"  {label:<39}: {len(papers_needing_r2)}")
    print(f"  Existing R2 assignments:               {total_existing_r2}")
    print(f"  Papers with existing R2 assignments:   {papers_with_existing_r2}")
    print(f"  Total R2 assignments needed:           {total_r2_needed_completed}")
    print(f"  New R2 assignments needed:             {new_needed_total}")

    if not args.include_incomplete:
        if total_completed > 0:
            extrapolated = new_needed_total * (total_papers / total_completed)
            print(f"  Extrapolated total R2 assignments:     {extrapolated:.1f} (approx. {round(extrapolated)})")
        else:
            print("  Extrapolated total R2 assignments:     N/A (no completed papers)")
    print("================================================================================")

    # Load constraints/limits, conflicts, RR reviews, and scores
    reviewer_limits = load_reviewer_limits(args.constraints)
    conflicts = load_conflicts(args.conflicts)
    rr_high_expertise = load_rr_high_expertise(args.reviews, r1_assignments)
    rr_low_expertise = load_rr_low_expertise(args.reviews)
    scores = load_scores(args.scores)

    # Load previous suggestions before solver runs (and before output file is overwritten)
    previous_suggestions = load_previous_suggestions(args.output)
    print(f"Loaded {len(previous_suggestions)} previous suggestions to clear.")

    print(f"\nConstraint Solver Input Stats:")
    print(f"  Reviewer limits:    {len(reviewer_limits)} exceptions loaded.")
    print(f"  Conflicts:          {len(conflicts)} conflict pairs loaded.")
    print(f"  Priority RR pairs:  {len(rr_high_expertise)} loaded.")
    print(f"  Low expertise RR:   {len(rr_low_expertise)} loaded.")
    print(f"  Combined scores:    {len(scores)} loaded.")

    # Solve
    assignments_made, success = solve_assignments(
        papers_needing_r2,
        pc_emails,
        erc_emails,
        reviewer_limits,
        r1_assignments,
        r2_assignments,
        conflicts,
        rr_high_expertise,
        rr_low_expertise,
        scores
    )

    if success:
        total_assigned = sum(len(revs) for revs in assignments_made.values())
        print(f"\nTentative assignments made: {total_assigned} across {len(assignments_made)} papers.")

        # Save
        if total_assigned > 0 or previous_suggestions:
            save_likely_r2_assignments(args.output, assignments_made, reviewer_names, previous_suggestions)

        # Save unsubmits
        save_likely_r2_unsubmits(args.unsubmit, assignments_made, r2_assignments, completed_emails)

        # Save actual R2 assignments and unsubmits
        save_real_r2_assignments(args.real_assignments, assignments_made, r2_assignments, completed_emails)

        # Existing R2 counts
        existing_r2_counts = defaultdict(int)
        for paper, revs in r2_assignments.items():
            for email in revs:
                existing_r2_counts[email] += 1

        # New R2 counts
        new_r2_counts = defaultdict(int)
        for paper, revs in assignments_made.items():
            for email in revs:
                new_r2_counts[email] += 1

        print("\n" + "="*80)
        print("Final Reviewer Load Analysis (R1 & R2 Combined)")
        print("="*80)
        print_combined_histogram(pc_emails, r1_counts, existing_r2_counts, new_r2_counts, "PC Reviewers")
        print("\n" + "-"*80)
        print_combined_histogram(erc_emails, r1_counts, existing_r2_counts, new_r2_counts, "ERC Reviewers")
        print("================================================================================")

if __name__ == "__main__":
    main()
