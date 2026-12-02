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

import math

EMAIL_ALIASES = {
    "yue.wu@yale.edu": "wuyue16pku@gmail.com",
    "harsh.desai@yale.edu": "hd2471@princeton.edu",
}

def normalize_email(email):
    e = email.strip().lower()
    return EMAIL_ALIASES.get(e, e)

def load_completed_reviews(reviews_path):
    """
    Loads completed full reviews (R1/R2) and RR review emails from the CSV.
    Returns:
    - completed_expertise: dict mapping paper ID to a list of (email, expertise) for full reviews
    - completed_confidence: dict mapping paper ID to a list of (email, confidence) for full reviews
    - completed_emails: dict mapping paper ID to a set of reviewer emails for full reviews
    - completed_rr_emails: dict mapping paper ID to a set of reviewer emails for RR reviews
    """
    completed_expertise = defaultdict(list)
    completed_confidence = defaultdict(list)
    completed_emails = defaultdict(set)
    completed_rr_emails = defaultdict(set)
    if not os.path.exists(reviews_path):
        print(f"Error: Reviews file not found at {reviews_path}")
        return completed_expertise, completed_confidence, completed_emails, completed_rr_emails

    with open(reviews_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper = row.get("paper", "").strip()
            email = normalize_email(row.get("email", ""))
            
            # Only full reviews (Overall Merit populated) count toward completed R1/R2 reviews, num_expert, and num_confident
            overall_merit = row.get("Overall Merit", "").strip()
            overall_strong = row.get("Overall strong ASPLOS paper", "").strip() or row.get("Overall Strong ASPLOS paper", "").strip()
            expertise_str = row.get("Reviewer expertise", "").strip()
            confidence_str = row.get("Confidence (Full review)", "").strip() or row.get("Reviewer confidence", "").strip() or row.get("Confidence", "").strip()
            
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
            elif overall_strong:
                completed_rr_emails[paper].add(email)
    return completed_expertise, completed_confidence, completed_emails, completed_rr_emails

def load_rr_assignments(rr_assignments_path):
    """
    Loads RR assignment counts per reviewer from the RR assignments CSV.
    """
    rr_counts = defaultdict(int)
    if not rr_assignments_path or not os.path.exists(rr_assignments_path):
        print(f"Warning: RR assignments file not found at {rr_assignments_path}")
        return rr_counts
    with open(rr_assignments_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            round_val = row.get("round", "").strip()
            action = row.get("action", "").strip()
            email = normalize_email(row.get("email", ""))
            if email and round_val == "RR" and action in ("primary", "primaryreview", ""):
                rr_counts[email] += 1
    return rr_counts

def reconcile_pczero(pczero_path, completed_emails, r1_assignments, reviewer_names):
    """
    Reconciles pczero.csv against completed R1 full reviews in reviews.csv.
    Notifies if any reviewers on pczero.csv have completed R1 reviews (and does NOT exclude them).
    Returns the set of reviewer emails who truly have 0 completed R1 reviews.
    """
    true_zero_emails = set()
    if not pczero_path or not os.path.exists(pczero_path):
        print(f"Warning: pczero file not found at {pczero_path}")
        return true_zero_emails

    r1_completed_by_reviewer = defaultdict(list)
    for paper, assigned_set in r1_assignments.items():
        done_set = completed_emails.get(paper, set())
        for email in assigned_set:
            if email in done_set:
                r1_completed_by_reviewer[email].append(paper)

    pczero_list = []
    with open(pczero_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            email = normalize_email(row.get("email", ""))
            if email:
                pczero_list.append(email)

    reconciled_active = []
    for email in pczero_list:
        done_papers = r1_completed_by_reviewer.get(email, [])
        if done_papers:
            reconciled_active.append((email, done_papers))
        else:
            true_zero_emails.add(email)

    print("\n" + "="*80)
    print(f"Reconciling pczero ({len(pczero_list)} listed in {pczero_path}) against completed R1 reviews:")
    print("="*80)
    if reconciled_active:
        print(f"  NOTICE: {len(reconciled_active)} reviewer(s) in pczero.csv HAVE completed R1 reviews and will NOT be excluded:")
        for email, papers in sorted(reconciled_active):
            gn, fn = reviewer_names.get(email, ("", ""))
            name = f"{gn} {fn}".strip() or email
            papers_sorted = sorted(papers, key=lambda p: int(p) if p.isdigit() else p)
            print(f"    - {name} <{email}>: completed {len(papers_sorted)} R1 review(s) (papers: {', '.join('#'+p for p in papers_sorted)})")
    else:
        print("  All reviewers in pczero.csv have 0 completed R1 reviews.")
    print(f"  Excluding {len(true_zero_emails)} reviewer(s) with 0 completed R1 reviews from R2 assignments.")
    print("="*80)
    return true_zero_emails

def load_reviewer_limits(constraints_path):
    """
    Loads reviewer assignment limits and blocked assignments from constraints.yaml.
    """
    if not os.path.exists(constraints_path):
        print(f"Warning: Constraints file not found at {constraints_path}")
        return {}, set()
    try:
        with open(constraints_path, 'r') as f:
            config = yaml.safe_load(f)
            limits = {normalize_email(k): v for k, v in config.get('reviewer_limits', {}).items()}
            blocked = {
                (str(item['paper']).strip(), normalize_email(item['email']))
                for item in config.get('blocked_assignments', [])
                if 'paper' in item and 'email' in item
            }
            return limits, blocked
    except Exception as e:
        print(f"Error reading constraints file: {e}")
        return {}, set()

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
                email = normalize_email(row.get("email", ""))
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
                email = normalize_email(row.get("email", ""))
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
                email = normalize_email(row.get("email", ""))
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
                reviewer = normalize_email(row.get("reviewer", ""))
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

def solve_assignments(papers_needing_r2, pc_emails, erc_emails, reviewer_limits, blocked_assignments, rr_counts, r1_assignments, r2_assignments, excluded_reviewers, conflicts, rr_high_expertise, rr_low_expertise, scores, pc_target_load=12.0, erc_target_load=4.0, rr_weight=0.333):
    """
    Sets up and solves the R2 reviewer assignment problem using OR-Tools.
    """
    solver = pywraplp.Solver.CreateSolver('SCIP')
    if not solver:
        print("Error: OR-Tools solver SCIP could not be created.")
        return {}, False

    y = {}
    all_reviewers = pc_emails | erc_emails
    
    # Calculate current R1 and R2 assignments for each reviewer
    r1_rev_counts = defaultdict(int)
    for paper, reviewers in r1_assignments.items():
        for r in reviewers:
            r1_rev_counts[r] += 1
    r2_rev_counts = defaultdict(int)
    for paper, reviewers in r2_assignments.items():
        for r in reviewers:
            r2_rev_counts[r] += 1

    # Weight of the load-balancing bonus relative to paper-reviewer match scores
    balance_weight = 30.0

    hard_capacity = {}
    deficit = {}
    for r in all_reviewers:
        if r in excluded_reviewers:
            hard_capacity[r] = 0
            deficit[r] = 0.0
            continue

        if r in pc_emails:
            target = pc_target_load
        elif r in erc_emails:
            target = erc_target_load
        else:
            target = 0.0

        if r in reviewer_limits:
            target = min(target, float(reviewer_limits[r]))

        net_so_far = rr_weight * rr_counts.get(r, 0) + r1_rev_counts.get(r, 0) + r2_rev_counts.get(r, 0)
        rem = max(0.0, target - net_so_far)
        deficit[r] = rem
        # Number of extra reviews that brings the reviewer closest to target (never beyond it by >= 0.5)
        hard_capacity[r] = int(math.floor(rem + 0.5 - 1e-9))

    obj_terms = []
    
    for paper, num_expert, num_confident, existing_r2, new_needed in papers_needing_r2:
        if new_needed == 0:
            continue
            
        paper_vars = []
        for r in all_reviewers:
            if hard_capacity.get(r, 0) <= 0:
                continue
            # Check if this reviewer is already assigned in R1 or R2
            if r in r1_assignments.get(paper, set()) or r in r2_assignments.get(paper, set()):
                continue
            # Check conflicts and blocked assignments
            if (paper, r) in conflicts or (paper, r) in blocked_assignments:
                continue
            # Check if the reviewer did a RR but had low expertise (1 or 2)
            if (paper, r) in rr_low_expertise:
                continue
                
            score = scores.get((paper, r), 0.0)
            if score <= 0.0 and (paper, r) not in rr_high_expertise:
                continue
            
            is_priority = (paper, r) in rr_high_expertise
            weight = score + 10000.0 if is_priority else score
            
            var = solver.BoolVar(f"y_{paper}_{r}")
            y[(paper, r)] = var
            paper_vars.append(var)
            obj_terms.append(weight * var)
            
        solver.Add(solver.Sum(paper_vars) == new_needed)

    # Reviewer load constraints: sum_{P} y[P, R] <= capacity[R], where capacity[R] is the
    # number of extra reviews that brings R closest to their target net load. This is a
    # strict cap: no reviewer is pushed past the load closest to target.
    # A small bonus proportional to the reviewer's remaining deficit steers assignments
    # toward the most under-loaded reviewers when capacity exceeds demand.
    reviewer_vars_dict = defaultdict(list)
    for (p, r), var in y.items():
        reviewer_vars_dict[r].append(var)
        
    for r in all_reviewers:
        vars_list = reviewer_vars_dict[r]
        if vars_list:
            solver.Add(solver.Sum(vars_list) <= hard_capacity[r])
            obj_terms.append(balance_weight * deficit[r] * solver.Sum(vars_list))

    solver.Maximize(solver.Sum(obj_terms))
    status = solver.Solve()
    
    assignments_made = defaultdict(list)
    success = False
    if status == pywraplp.Solver.OPTIMAL or status == pywraplp.Solver.FEASIBLE:
        print(f"\nSolver found a solution (status={status}).")
        success = True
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
    dir_name = os.path.dirname(output_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)
        
    try:
        with open(output_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'tag', 'tag_value'])
            
            for paper, tag in previous_suggestions:
                writer.writerow([paper, 'cleartag', tag, ''])
            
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

def print_net_load_report(label, emails, target, rr_counts, r1_counts, existing_r2_counts, new_r2_counts, rr_weight, excluded_reviewers, reviewer_limits, reviewer_names):
    """
    Prints the distribution of net load (rr_weight * RR + R1 + R2) for a group of reviewers,
    and lists every reviewer whose net load is more than 2/3 of a review away from the target.
    """
    total_members = len(emails)
    print(f"\nNet Load Distribution for {label} (Total: {total_members}, Target: {target:.2f}):")
    if total_members == 0:
        print("  No members.")
        return

    rows = []
    for email in emails:
        rr = rr_counts.get(email, 0)
        r1 = r1_counts.get(email, 0)
        r2_old = existing_r2_counts.get(email, 0)
        r2_new = new_r2_counts.get(email, 0)
        net = rr_weight * rr + r1 + r2_old + r2_new
        rows.append((email, rr, r1, r2_old, r2_new, net))

    hist = Counter(round(net, 2) for _, _, _, _, _, net in rows)
    print(f"  {'Net load':<10} {'Reviewers':^18}")
    print("  " + "-"*30)
    for net in sorted(hist.keys()):
        count = hist[net]
        pct = (count / total_members) * 100
        print(f"  {net:<10.2f} {count:3d} ({pct:5.1f}%)")

    nets = [net for _, _, _, _, _, net in rows]
    print(f"  Min {min(nets):.2f} / Mean {sum(nets) / len(nets):.2f} / Max {max(nets):.2f}")

    outliers = [row for row in rows if abs(row[5] - target) > 2.0 / 3.0 + 1e-6]
    if outliers:
        print(f"\n  {label} reviewers more than 0.67 from target ({len(outliers)}):")
        for email, rr, r1, r2_old, r2_new, net in sorted(outliers, key=lambda row: (row[5], row[0])):
            given_name, family_name = reviewer_names.get(email, ("", ""))
            name = f"{given_name} {family_name}".strip() or email
            notes = []
            if email in reviewer_limits:
                notes.append(f"limit={reviewer_limits[email]} in constraints")
            if email in excluded_reviewers:
                notes.append("excluded (zero completed reviews)")
            if r1 == 0 and r2_old == 0:
                notes.append("no R1 assignments")
            note = "; ".join(notes) if notes else "NO NOTE"
            print(f"    {net:5.2f}  {name} <{email}>: RR={rr} R1={r1} R2={r2_old}+{r2_new}  [{note}]")
    else:
        print(f"\n  All {label} reviewers are within 0.67 of the target.")

def save_likely_r2_unsubmits(unsubmit_path, assignments_made, r2_assignments, completed_rr_emails):
    dir_name = os.path.dirname(unsubmit_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)

    unsubmits = []
    
    # 1. Check existing R2 assignments that have an RR review needing unsubmit
    for paper, reviewers in r2_assignments.items():
        for r in reviewers:
            if r in completed_rr_emails.get(paper, set()):
                unsubmits.append((paper, r))

    # 2. Check new R2 assignments that have an RR review needing unsubmit
    for paper, reviewers in assignments_made.items():
        for r in reviewers:
            if r in completed_rr_emails.get(paper, set()):
                unsubmits.append((paper, r))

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

def save_real_r2_assignments(output_path, assignments_made, r2_assignments, completed_rr_emails):
    dir_name = os.path.dirname(output_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)

    rows = []
    
    # 1. Collect unsubmits (unsubmitreview) for RR reviews promoted to R2
    unsubmits = []
    for paper, reviewers in r2_assignments.items():
        for r in reviewers:
            if r in completed_rr_emails.get(paper, set()):
                unsubmits.append((paper, r))
    for paper, reviewers in assignments_made.items():
        for r in reviewers:
            if r in completed_rr_emails.get(paper, set()):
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
        default=None,
        help="Path to PC info CSV file (default: data/from-hotcrp/asplos27-sep-pcinfo-rr.csv if present, else data/from-hotcrp/asplos27-sep-pcinfo.csv)"
    )
    parser.add_argument(
        "--rr-assignments",
        default="data/to-hotcrp/asplos27-sep-pc-assignments.csv",
        help="Path to RR assignments CSV file (default: data/to-hotcrp/asplos27-sep-pc-assignments.csv)"
    )
    parser.add_argument(
        "--assignments",
        default="../reviews/data/from-hotcrp/asplos27-sep-pcassignments.csv",
        help="Path to HotCRP assignments CSV file (default: ../reviews/data/from-hotcrp/asplos27-sep-pcassignments.csv)"
    )
    parser.add_argument(
        "--reviews",
        default="../reviews/data/from-hotcrp/asplos27-sep-reviews.csv",
        help="Path to reviews CSV file (default: ../reviews/data/from-hotcrp/asplos27-sep-reviews.csv)"
    )
    parser.add_argument(
        "--pczero",
        default="../reviews/data/from-hotcrp/asplos27-sep-pczero.csv",
        help="Path to pczero CSV file of reviewers with zero R1 reviews (default: ../reviews/data/from-hotcrp/asplos27-sep-pczero.csv)"
    )
    parser.add_argument(
        "--ignore-pczero",
        action="store_true",
        help="Do not exclude reviewers in pczero.csv from R2 assignments."
    )
    parser.add_argument(
        "--pc-target-load",
        type=float,
        default=12.0,
        help="Target net total review load for Full PC reviewers (default: 12.0)"
    )
    parser.add_argument(
        "--erc-target-load",
        type=float,
        default=4.0,
        help="Target net total review load for ERC reviewers (default: 4.0)"
    )
    parser.add_argument(
        "--rr-weight",
        type=float,
        default=1.0 / 3.0,
        help="Weight of each RR review toward net total load (default: 1/3)"
    )
    parser.add_argument(
        "--constraints",
        default="constraints.yaml",
        help="Path to constraints YAML file (default: constraints.yaml)"
    )
    parser.add_argument(
        "--conflicts",
        default="data/from-hotcrp/asplos27-sep-pcconflicts.csv",
        help="Path to HotCRP pcconflicts CSV file (default: data/from-hotcrp/asplos27-sep-pcconflicts.csv)"
    )
    parser.add_argument(
        "--scores",
        default="data/paper-reviewer-combined-scores.csv",
        help="Path to combined scores CSV file (default: data/paper-reviewer-combined-scores.csv)"
    )
    parser.add_argument(
        "--output",
        default="data/to-hotcrp/asplos27-sep-likely-r2-assignments.csv",
        help="Path to output tentative assignments CSV (default: data/to-hotcrp/asplos27-sep-likely-r2-assignments.csv)"
    )
    parser.add_argument(
        "--unsubmit",
        default="data/to-hotcrp/asplos27-sep-likely-r2-unsubmit.csv",
        help="Path to save R2 unsubmit CSV file (default: data/to-hotcrp/asplos27-sep-likely-r2-unsubmit.csv)"
    )
    parser.add_argument(
        "--real-assignments",
        default="data/to-hotcrp/asplos27-sep-r2-assignments.csv",
        help="Path to save actual R2 assignments CSV including unsubmits (default: data/to-hotcrp/asplos27-sep-r2-assignments.csv)"
    )
    parser.add_argument(
        "--include-incomplete",
        action="store_true",
        help="Make R2 assignments even for papers with outstanding R1 reviews, based on submitted reviews."
    )
    args = parser.parse_args()

    if args.pcinfo is None:
        cand_rr = "data/from-hotcrp/asplos27-sep-pcinfo-rr.csv"
        cand_default = "data/from-hotcrp/asplos27-sep-pcinfo.csv"
        args.pcinfo = cand_rr if os.path.exists(cand_rr) else cand_default

    # Load PC/ERC members
    raw_pc_emails, raw_erc_emails, raw_reviewer_names = load_pc_erc(args.pcinfo)
    pc_emails = {normalize_email(e) for e in raw_pc_emails}
    erc_emails = {normalize_email(e) for e in raw_erc_emails}
    reviewer_names = {normalize_email(e): v for e, v in raw_reviewer_names.items()}
    
    # Load RR and R1 assignments
    rr_counts = load_rr_assignments(args.rr_assignments)
    raw_r1_counts = load_r1_assignments(args.assignments)
    r1_counts = {normalize_email(e): c for e, c in raw_r1_counts.items()}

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
    raw_r1_assignments, raw_r2_assignments = load_r1_and_r2_assignments(args.assignments)
    r1_assignments = {p: {normalize_email(e) for e in revs} for p, revs in raw_r1_assignments.items()}
    r2_assignments = {p: {normalize_email(e) for e in revs} for p, revs in raw_r2_assignments.items()}
    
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

    # Completed reviews (full reviews only for expertise/confidence/R1 completion; RR emails for unsubmits)
    completed_expertise, completed_confidence, completed_emails, completed_rr_emails = load_completed_reviews(args.reviews)

    # Reconcile pczero.csv against completed full reviews
    if args.ignore_pczero:
        excluded_reviewers = set()
    else:
        excluded_reviewers = reconcile_pczero(args.pczero, completed_emails, r1_assignments, reviewer_names)

    # Also exclude any reviewer with 0 R1 assignments and 0 completed RR/R1 reviews in reviews.csv (e.g. rr-zero/removed)
    all_completed_any_round = set()
    for revs in completed_emails.values():
        all_completed_any_round.update(revs)
    for revs in completed_rr_emails.values():
        all_completed_any_round.update(revs)
    for r in (pc_emails | erc_emails):
        if r1_counts.get(r, 0) == 0 and r not in all_completed_any_round:
            excluded_reviewers.add(r)

    # Print Net Load Summary
    for label, group_emails, target in [("Full PC", pc_emails, args.pc_target_load), ("ERC", erc_emails, args.erc_target_load)]:
        active_group = [e for e in group_emails if e not in excluded_reviewers]
        if group_emails:
            avg_rr = sum(rr_counts.get(e, 0) for e in group_emails) / len(group_emails)
            avg_r1 = sum(r1_counts.get(e, 0) for e in group_emails) / len(group_emails)
            avg_net = sum(args.rr_weight * rr_counts.get(e, 0) + r1_counts.get(e, 0) for e in group_emails) / len(group_emails)
            avg_rem = target - avg_net
            print(f"\n{label} Net Load Summary (All {len(group_emails)}, Active {len(active_group)}, Target {target:.1f}):")
            print(f"  Avg RR assigned: {avg_rr:.2f} (x{args.rr_weight} = {avg_rr*args.rr_weight:.2f})")
            print(f"  Avg R1 assigned: {avg_r1:.2f}")
            print(f"  Avg Net load so far: {avg_net:.2f} -> Avg remaining R2 capacity: {avg_rem:.2f}")

    # Find completed and incomplete papers
    completed_papers = set()
    for paper, assigned_emails in r1_assignments.items():
        if assigned_emails:
            done_emails = completed_emails.get(paper, set())
            if assigned_emails.issubset(done_emails):
                completed_papers.add(paper)

    total_papers = len(r1_assignments)
    total_completed = len(completed_papers)

    papers_to_consider = [paper for paper, assigned in r1_assignments.items() if assigned]

    new_needed_total = 0
    completed_needed_papers = 0
    completed_needed_reviews = 0
    guaranteed_incomplete_papers = 0
    guaranteed_incomplete_reviews = 0
    papers_needing_r2 = []

    r2_insufficient_papers = []
    pending_r2_papers = []

    for paper in papers_to_consider:
        assigned_emails = r1_assignments.get(paper, set())
        r2_set = r2_assignments.get(paper, set())
        done_emails = completed_emails.get(paper, set())
        missing_r1 = len(assigned_emails - done_emails)
        completed_r1 = len(assigned_emails & done_emails)
        completed_r2 = len(r2_set & done_emails)
        pending_r2 = len(r2_set - done_emails)

        exp_list = completed_expertise.get(paper, [])
        conf_list = completed_confidence.get(paper, [])
        
        num_expert = sum(1 for _, exp in exp_list if exp >= 3)
        num_confident = sum(1 for _, conf in conf_list if conf >= 2)
        num_completed = completed_r1 + completed_r2 if paper in papers_with_r1 else completed_r2

        if args.include_incomplete:
            # Evaluate strictly on submitted reviews so far (no further R1 reviews will arrive)
            eff_expert = num_expert
            eff_confident = num_confident
            eff_count = num_completed
        else:
            # Optimistically assume any missing R1 reviews will have expertise >= 3 and confidence >= 2;
            # only assign R2 to incomplete papers if they are guaranteed to need R2 even in the best case
            eff_expert = num_expert + missing_r1
            eff_confident = num_confident + missing_r1
            eff_count = (num_completed + missing_r1) if paper in papers_with_r1 else completed_r2
        
        # 1. Remaining R2 requirement based on expertise (>= 2 with exp >= 3) and confidence (>= 2 with conf >= 2)
        rem_by_quality = max(0, 2 - eff_expert, 2 - eff_confident)
            
        # 2. Remaining R1/R2 total count constraint: must have at least 3 full reviews
        rem_by_min_count = max(0, 3 - eff_count)
        
        rem_needed = max(rem_by_quality, rem_by_min_count)
        existing_r2 = len(r2_set)

        if existing_r2 > 0:
            # 1) Papers with completed R2 reviews that are still insufficient (even after any pending R2) -> manual assignment (r2-insufficient)
            # 2) Papers with pending R2 reviews -> treat as ambiguous and take no solver action
            new_needed = 0
            if completed_r2 > 0 and rem_needed > pending_r2:
                r2_insufficient_papers.append(paper)
            elif pending_r2 > 0:
                pending_r2_papers.append(paper)
        else:
            new_needed = rem_needed

        needed_total = existing_r2 + new_needed
        
        if needed_total > 0:
            new_needed_total += new_needed
            if new_needed > 0:
                if paper in completed_papers:
                    completed_needed_papers += 1
                    completed_needed_reviews += new_needed
                else:
                    guaranteed_incomplete_papers += 1
                    guaranteed_incomplete_reviews += new_needed

            if new_needed > 0 or existing_r2 > 0:
                papers_needing_r2.append((paper, num_expert, num_confident, existing_r2, new_needed))

    total_existing_r2 = sum(len(revs) for revs in r2_assignments.values())
    papers_with_existing_r2 = sum(1 for revs in r2_assignments.values() if len(revs) > 0)
    total_r2_needed_completed = sum(existing_r2 + new_needed for _, _, _, existing_r2, new_needed in papers_needing_r2)

    print("\nR2 Assignment Analysis:")
    print(f"  Total papers in R1 assignments:        {total_papers}")
    print(f"  Papers with all R1 reviews completed:  {total_completed}")
    print(f"  Papers with existing R2 assignments:   {papers_with_existing_r2} ({total_existing_r2} reviews)")
    print(f"    - Completed R2 still insufficient:   {len(r2_insufficient_papers)} ({sorted(r2_insufficient_papers, key=int)})")
    print(f"    - Pending R2 (no action taken):      {len(pending_r2_papers)}")
    print(f"  Completed R1 papers needing new R2:    {completed_needed_papers} ({completed_needed_reviews} reviews)")
    if args.include_incomplete:
        print(f"  Incomplete R1 papers needing new R2:   {guaranteed_incomplete_papers} ({guaranteed_incomplete_reviews} reviews)")
    else:
        print(f"  Incomplete R1 papers guaranteed R2:    {guaranteed_incomplete_papers} ({guaranteed_incomplete_reviews} reviews)")
    print(f"  Total papers needing R2 (old + new):   {len(papers_needing_r2)}")
    print(f"  Total R2 assignments (old + new):      {total_r2_needed_completed}")
    print(f"  New R2 assignments needed this batch:  {new_needed_total} across {completed_needed_papers + guaranteed_incomplete_papers} papers")

    if not args.include_incomplete:
        if total_completed > 0:
            extrapolated = completed_needed_reviews * (total_papers / total_completed)
            pct = (new_needed_total / extrapolated) * 100 if extrapolated > 0 else 0.0
            print(f"  Extrapolated total R2 assignments:     {extrapolated:.1f} (approx. {round(extrapolated)}; {pct:.1f}% assigned in this batch)")
        else:
            print("  Extrapolated total R2 assignments:     N/A (no completed papers)")
    print("================================================================================")

    # Load constraints/limits, conflicts, RR reviews, and scores
    reviewer_limits, blocked_assignments = load_reviewer_limits(args.constraints)
    conflicts = load_conflicts(args.conflicts)
    rr_high_expertise = load_rr_high_expertise(args.reviews, r1_assignments)
    rr_low_expertise = load_rr_low_expertise(args.reviews)
    scores = load_scores(args.scores)

    # Load previous suggestions before solver runs (and before output file is overwritten)
    previous_suggestions = load_previous_suggestions(args.output)
    print(f"Loaded {len(previous_suggestions)} previous suggestions to clear.")

    print(f"\nConstraint Solver Input Stats:")
    print(f"  Reviewer limits:     {len(reviewer_limits)} exceptions loaded.")
    print(f"  Blocked assignments: {len(blocked_assignments)} loaded.")
    print(f"  Excluded reviewers:  {len(excluded_reviewers)} excluded.")
    print(f"  Conflicts:           {len(conflicts)} conflict pairs loaded.")
    print(f"  Priority RR pairs:   {len(rr_high_expertise)} loaded.")
    print(f"  Low expertise RR:    {len(rr_low_expertise)} loaded.")
    print(f"  Combined scores:     {len(scores)} loaded.")

    # Solve
    assignments_made, success = solve_assignments(
        papers_needing_r2,
        pc_emails,
        erc_emails,
        reviewer_limits,
        blocked_assignments,
        rr_counts,
        r1_assignments,
        r2_assignments,
        excluded_reviewers,
        conflicts,
        rr_high_expertise,
        rr_low_expertise,
        scores,
        pc_target_load=args.pc_target_load,
        erc_target_load=args.erc_target_load,
        rr_weight=args.rr_weight
    )

    if success:
        total_assigned = sum(len(revs) for revs in assignments_made.values())
        print(f"\nTentative assignments made: {total_assigned} across {len(assignments_made)} papers.")

        # Save
        if total_assigned > 0 or previous_suggestions:
            save_likely_r2_assignments(args.output, assignments_made, reviewer_names, previous_suggestions)

        # Save unsubmits
        save_likely_r2_unsubmits(args.unsubmit, assignments_made, r2_assignments, completed_rr_emails)

        # Save actual R2 assignments and unsubmits
        save_real_r2_assignments(args.real_assignments, assignments_made, r2_assignments, completed_rr_emails)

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

        print("\n" + "="*80)
        print(f"Net Reviewer Load Including RR (RR x {args.rr_weight:.4f} + R1 + R2)")
        print("="*80)
        print_net_load_report("Full PC", pc_emails, args.pc_target_load, rr_counts, r1_counts,
                              existing_r2_counts, new_r2_counts, args.rr_weight,
                              excluded_reviewers, reviewer_limits, reviewer_names)
        print("\n" + "-"*80)
        print_net_load_report("ERC", erc_emails, args.erc_target_load, rr_counts, r1_counts,
                              existing_r2_counts, new_r2_counts, args.rr_weight,
                              excluded_reviewers, reviewer_limits, reviewer_names)
        print("================================================================================")

if __name__ == "__main__":
    main()

