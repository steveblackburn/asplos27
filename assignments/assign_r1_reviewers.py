import argparse
import collections
import csv
import glob
import os
import re
from ortools.linear_solver import pywraplp
import yaml

def get_deciles(values):
    if not values:
        return []
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    deciles = []
    for i in range(1, 11):
        idx = int(i * n / 10) - 1
        idx = max(0, min(idx, n - 1))
        deciles.append(sorted_vals[idx])
    return deciles

def parse_reviews_txt(txt_file):
    expertise_map = {}
    reviewer_letters = {}
    like_paper_map = {}
    if not txt_file or not os.path.exists(txt_file):
        print(f"Warning: Reviews text file not found: {txt_file}")
        return expertise_map, reviewer_letters, like_paper_map
        
    print(f"Reading missing expertise, reviewer letters, and preferences from reviews text dump: {txt_file}")
    current_paper = None
    current_reviewer = None
    current_letter = None
    
    try:
        with open(txt_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()
    except Exception as e:
        print(f"Warning: Failed to read {txt_file}: {e}")
        return expertise_map, reviewer_letters, like_paper_map
        
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        
        # Check paper header
        paper_match = re.search(r"Paper #(\d+)", line)
        if paper_match:
            current_paper = paper_match.group(1)
            current_reviewer = None
            current_letter = None
            
        # Check review header (to get letter A, B, etc)
        review_match = re.search(r"Review #\d+([A-Z])", line)
        if review_match:
            current_letter = review_match.group(1)
            
        # Check reviewer email
        if line.startswith("* Reviewer:"):
            email_match = re.search(r"<([^>]+)>", line)
            if email_match:
                current_reviewer = email_match.group(1).strip()
            else:
                parts = line.split()
                if parts:
                    current_reviewer = parts[-1].strip()
            if current_paper and current_reviewer and current_letter:
                reviewer_letters[(current_paper, current_reviewer)] = current_letter
                    
        # Check reviewer expertise
        if line == "Reviewer expertise" and i + 1 < n and lines[i+1].strip().startswith("---"):
            if i + 2 < n:
                next_line = lines[i+2].strip()
                digit_match = re.match(r"(\d+)\.", next_line)
                if digit_match and current_paper and current_reviewer:
                    val = int(digit_match.group(1))
                    expertise_map[(current_paper, current_reviewer)] = val
            i += 2
            continue
            
        # Check "Would you like to review the full paper?" response
        if line == "Would you like to review the full paper?" and i + 1 < n and lines[i+1].strip().startswith("---"):
            if i + 2 < n:
                ans = lines[i+2].strip().lower()
                if ans == "yes" and current_paper and current_reviewer:
                    like_paper_map[(current_paper, current_reviewer)] = True
            i += 2
            continue
            
        i += 1
        
    return expertise_map, reviewer_letters, like_paper_map

def main():
    parser = argparse.ArgumentParser(description="Assign R1 reviewers to papers using OR-Tools.")
    parser.add_argument("--prefix", default="asplos27-sep", help="Conference prefix (default: asplos27-sep)")
    parser.add_argument("--batch", default="b", help="Batch identifier (e.g. 'a', 'b', default: 'b')")
    parser.add_argument("--r1-advance", default=None, help="R1 advanced papers CSV (default: data/from-hotcrp/<prefix>-r1-advance-<batch>.csv)")
    parser.add_argument("--prior-assignments", default=None, help="Prior R1 assignments CSV (default: data/to-hotcrp/<prefix>-r1-pc-assignments.csv)")
    parser.add_argument("--rejected-papers", default="84", help="Comma-separated list of papers rejected after prior batch (default: '84')")
    parser.add_argument("--r1-pre-assignments", default=None, help="Existing R1 assignments glob pattern for current batch")
    parser.add_argument("--rr-reviews", default=None, help="Self-scored RR reviews CSV (default: ../reviews/data/from-hotcrp/<prefix>-reviews.csv)")
    parser.add_argument("--rr-reviews-txt", default=None, help="Self-scored reviews text dump file (default: data/from-hotcrp/<prefix>-reviews.txt)")
    parser.add_argument("--scores", default="data/paper-reviewer-combined-scores.csv", help="Combined scores CSV")
    parser.add_argument("--constraints", default="constraints.yaml", help="Constraints YAML file")
    parser.add_argument("--demographics", default="data/from-sheets/pc-demographics.csv", help="PC demographics CSV")
    parser.add_argument("--pcinfo", default=None, help="PC info CSV (default: data/from-hotcrp/<prefix>-pcinfo.csv)")
    parser.add_argument("--output", default=None, help="Output HotCRP assignments CSV (default: data/to-hotcrp/<prefix>-r1-pc-assignments-<batch>.csv)")
    parser.add_argument("--unsubmit-output", default=None, help="Output HotCRP unsubmit reviews CSV (default: data/to-hotcrp/<prefix>-r1-unsubmit-<batch>.csv)")
    parser.add_argument("--min-relative-score", type=float, default=0.0, help="Minimum relative score fraction for each paper (default: 0.0)")
    parser.add_argument("--tpms-scores", default="data/paper-reviewer-scaled-tpms.csv", help="TPMS scores CSV file")
    parser.add_argument("--topic-scores", default="data/paper-reviewer-scaled-topic.csv", help="Topic scores CSV file")
    parser.add_argument("--stats-file", default=None, help="Output assignment stats CSV (default: data/analysis/r1-pc-assignment-stats-<batch>.csv)")
    parser.add_argument("--context-file", default=None, help="Output assignment context CSV (default: data/analysis/r1-pc-assignment-context-<batch>.csv)")
    parser.add_argument("--tags-output", default=None, help="Output HotCRP paper tags CSV (default: data/to-hotcrp/<prefix>-r1-papertags-<batch>.csv)")
    parser.add_argument("--like-full-paper-weight", type=int, default=12, help="Weight to add if reviewer wants to review full paper")
    parser.add_argument("--max-expertise-2-per-paper", type=int, default=2, help="Maximum number of expertise-2 reviewers per paper")
    parser.add_argument("--min-full-pc-total-load", type=int, default=None, help="Minimum total R1 reviews per Full PC reviewer across all batches")
    parser.add_argument("--max-full-pc-total-load", type=int, default=None, help="Maximum total R1 reviews per Full PC reviewer across all batches")
    parser.add_argument("--min-erc-total-load", type=int, default=None, help="Minimum total R1 reviews per ERC reviewer across all batches")
    parser.add_argument("--max-erc-total-load", type=int, default=None, help="Maximum total R1 reviews per ERC reviewer across all batches")
    parser.add_argument("--clearreview", action="store_true", default=False, help="Include 'all,clearreview,all,R1' in HotCRP output (default: False for batch safety)")
    parser.add_argument("--cleartags", action="store_true", default=False, help="Include 'all,cleartag' in tags output (default: False for batch safety)")
    parser.add_argument("--enforce-rr-reassignment", action="store_true", default=False, help="Enforce at least 1 RR reassignment for Full PC (default: False for partial batches)")
    args = parser.parse_args()

    prefix = args.prefix
    batch_suffix = f"-{args.batch}" if args.batch else ""

    if args.r1_advance is None:
        cand_batch = f"data/from-hotcrp/{prefix}-r1-advance{batch_suffix}.csv"
        cand_b = f"data/from-hotcrp/{prefix}-r1-advance-b.csv"
        cand_a = f"data/from-hotcrp/{prefix}-r1-advance-a.csv"
        cand_default = f"data/from-hotcrp/{prefix}-r1-advance.csv"
        if batch_suffix and os.path.exists(cand_batch):
            args.r1_advance = cand_batch
        elif os.path.exists(cand_b):
            args.r1_advance = cand_b
        elif os.path.exists(cand_a):
            args.r1_advance = cand_a
        else:
            args.r1_advance = cand_default

    if args.prior_assignments is None and args.batch != 'a':
        cand_prior = f"data/to-hotcrp/{prefix}-r1-pc-assignments.csv"
        if os.path.exists(cand_prior):
            args.prior_assignments = cand_prior

    if args.rr_reviews is None:
        args.rr_reviews = f"../reviews/data/from-hotcrp/{prefix}-reviews.csv"
    if args.rr_reviews_txt is None:
        cand_txt = f"data/from-hotcrp/{prefix}-reviews.txt"
        if os.path.exists(cand_txt):
            args.rr_reviews_txt = cand_txt
    if args.pcinfo is None:
        cand_rr = f"data/from-hotcrp/{prefix}-pcinfo-rr.csv"
        cand_default = f"data/from-hotcrp/{prefix}-pcinfo.csv"
        args.pcinfo = cand_rr if os.path.exists(cand_rr) else cand_default
    if args.output is None:
        args.output = f"data/to-hotcrp/{prefix}-r1-pc-assignments{batch_suffix}.csv"
    if args.unsubmit_output is None:
        args.unsubmit_output = f"data/to-hotcrp/{prefix}-r1-unsubmit{batch_suffix}.csv"
    if args.tags_output is None:
        args.tags_output = f"data/to-hotcrp/{prefix}-r1-papertags{batch_suffix}.csv"
    if args.stats_file is None:
        args.stats_file = f"data/analysis/r1-pc-assignment-stats{batch_suffix}.csv"
    if args.context_file is None:
        args.context_file = f"data/analysis/r1-pc-assignment-context{batch_suffix}.csv"

    # 1. Read constraints
    print(f"Reading constraints from {args.constraints}")
    try:
        with open(args.constraints, 'r') as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        print(f"Error: Constraints file not found: {args.constraints}")
        return

    reviews_per_paper = config.get('reviews_per_paper', 3)
    max_erc_reviews_per_paper = config.get('max_erc_reviews_per_paper', 1)
    min_senior_reviewers_per_paper = config.get('min_senior_reviewers_per_paper', 1)
    reviewer_limits = config.get('reviewer_limits', {})
    erc_load_factor = config.get('erc_load_factor', 0.333)
    max_r1_pc_reviews_per_reviewer = config.get('max_r1_pc_reviews_per_reviewer', 4)
    max_r1_erc_reviews_per_reviewer = config.get('max_r1_erc_reviews_per_reviewer', 2)
    blocked_assignments = {
        (str(item['paper']), item['email'].strip().lower())
        for item in config.get('blocked_assignments', [])
        if 'paper' in item and 'email' in item
    }
    if blocked_assignments:
        print(f"Loaded {len(blocked_assignments)} blocked assignments from {args.constraints}")

    # 2. Read PC info for roles and names
    print(f"Reading PC info from {args.pcinfo}")
    full_reviewers = set()
    erc_reviewers = set()
    email_to_info = {}
    try:
        with open(args.pcinfo, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row['email']
                tags = row.get('tags', '')
                given_name = row.get('given_name', '')
                family_name = row.get('family_name', '')
                
                role = ''
                if 'pc-full' in tags:
                    full_reviewers.add(email)
                    role = 'p'
                elif 'erc' in tags:
                    erc_reviewers.add(email)
                    role = 'e'
                    
                if email:
                    email_to_info[email] = {
                        'name': f"{given_name} {family_name}".strip(),
                        'role': role,
                        'seniority': 'J',
                        'field': ''
                    }
    except FileNotFoundError:
        print(f"Error: PC info file not found: {args.pcinfo}")
        return

    # 3. Read demographics for seniority and fields
    print(f"Reading demographics from {args.demographics}")
    senior_reviewers = set()
    try:
        with open(args.demographics, 'r', newline='', encoding='utf-8') as f:
            sample = f.read(2048)
            f.seek(0)
            first_line = sample.splitlines()[0].lower() if sample else ""
            has_header = "email" in first_line or "seniority" in first_line
            if has_header:
                reader = csv.DictReader(f)
                for r in reader:
                    row_map = {k.lower().strip(): v.strip() for k, v in r.items() if k}
                    email = row_map.get("email", "")
                    field_val = ""
                    for k in ["academia/industry/government", "field"]:
                        if k in row_map:
                            field_val = row_map[k].lower()
                            break
                    field = ''
                    if 'acad' in field_val:
                        field = 'A'
                    elif 'ind' in field_val:
                        field = 'I'
                    elif 'gov' in field_val:
                        field = 'G'
                    elif field_val:
                        field = field_val[0].upper()

                    seniority = row_map.get("seniority", "")
                    if seniority == 'S':
                        senior_reviewers.add(email)

                    if email in email_to_info:
                        email_to_info[email]['seniority'] = seniority
                        email_to_info[email]['field'] = field
            else:
                reader = csv.reader(f)
                for row in reader:
                    if len(row) >= 7:
                        email = row[2].strip()
                        field_val = row[5].strip().lower()
                        field = ''
                        if 'acad' in field_val:
                            field = 'A'
                        elif 'ind' in field_val:
                            field = 'I'
                        elif 'gov' in field_val:
                            field = 'G'
                        elif field_val:
                            field = field_val[0].upper()

                        seniority = row[-1].strip()
                        if seniority == 'S':
                            senior_reviewers.add(email)

                        if email in email_to_info:
                            email_to_info[email]['seniority'] = seniority
                            email_to_info[email]['field'] = field
        print(f"Loaded {len(senior_reviewers)} senior reviewers from {args.demographics}")
    except FileNotFoundError:
        print(f"Error: Demographics file not found: {args.demographics}")
        return

    # 4. Read R1 advanced papers list
    print(f"Reading R1 advanced papers from {args.r1_advance}")
    r1_papers = set()
    try:
        with open(args.r1_advance, 'r', encoding='utf-8') as f:
            sample = f.read(2048)
            f.seek(0)
            first_line = sample.splitlines()[0] if sample else ""
            # Check if there is a recognizable header
            possible_cols = ['id', 'paper', 'paper_id', 'submission']
            lower_first = first_line.lower()
            if any(col in lower_first for col in possible_cols):
                reader = csv.DictReader(f)
                id_col = None
                for col in reader.fieldnames or []:
                    if col.lower().strip() in possible_cols:
                        id_col = col
                        break
                if id_col:
                    for row in reader:
                        p_val = row.get(id_col, '').strip()
                        if p_val:
                            r1_papers.add(p_val)
                else:
                    f.seek(0)
                    for line in f:
                        parts = line.strip().split(',')
                        if parts and parts[0].strip().isdigit():
                            r1_papers.add(parts[0].strip())
            else:
                for line in f:
                    parts = line.strip().split(',')
                    if parts and parts[0].strip().isdigit():
                        r1_papers.add(parts[0].strip())
        print(f"Loaded {len(r1_papers)} advanced papers from {args.r1_advance}")
    except FileNotFoundError:
        print(f"Error: R1 advance papers file not found: {args.r1_advance}")
        return

    # 5. Load prior batch assignments and current batch pre-assignments
    rejected_papers = set(p.strip() for p in args.rejected_papers.split(',') if p.strip())
    if rejected_papers:
        print(f"Rejected papers from prior rounds to ignore: {rejected_papers}")

    prior_assignments = set()
    prior_active_papers = set()
    reviewer_prior_assigned_count = collections.defaultdict(int)

    if args.prior_assignments and os.path.exists(args.prior_assignments):
        print(f"Loading prior R1 assignments from {args.prior_assignments}")
        with open(args.prior_assignments, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row.get('paper', '').strip()
                email = row.get('email', '').strip()
                action = row.get('action', '').strip()
                if action in ('primary', ''):
                    if paper in rejected_papers:
                        continue
                    prior_assignments.add((paper, email))
                    prior_active_papers.add(paper)
                    reviewer_prior_assigned_count[email] += 1
        print(f"Loaded {len(prior_assignments)} prior assignments across {len(prior_active_papers)} active papers.")

    pre_assignments = set()
    pre_assigned_papers = collections.defaultdict(list)
    reviewer_pre_assigned_count = collections.defaultdict(int)

    if args.r1_pre_assignments:
        r1_files = [
            f for f in glob.glob(args.r1_pre_assignments) 
            if os.path.abspath(f) != os.path.abspath(args.output) 
            and (args.prior_assignments is None or os.path.abspath(f) != os.path.abspath(args.prior_assignments))
            and not f.endswith('-unsubmit.csv') 
            and not f.endswith('-unsubmit-b.csv')
            and not f.endswith('-papertags.csv')
            and not f.endswith('-papertags-b.csv')
            and 'undo-unsubmit' not in f
        ]
        for r1_file in r1_files:
            with open(r1_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    paper = row.get('paper', '').strip()
                    email = row.get('email', '').strip()
                    action = row.get('action', '').strip()
                    if action in ('primary', ''):
                        if paper in r1_papers:
                            pre_assignments.add((paper, email))
                            pre_assigned_papers[paper].append(email)
                            reviewer_pre_assigned_count[email] += 1
                        elif paper not in prior_active_papers and paper not in rejected_papers:
                            print(f"Warning: Pre-assigned paper {paper} is not in current batch or prior active papers list!")
    if pre_assignments:
        print(f"Loaded {len(pre_assignments)} pre-assignments for current batch ({len(pre_assigned_papers)} papers).")

    # 6. Read self-scored RR reviews and map expertise/preferences
    print(f"Reading self-scored expertise and preferences from {args.rr_reviews}")
    self_scored_expertise = {}
    reviewer_preferences = {}
    try:
        with open(args.rr_reviews, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row['paper']
                email = row['email']
                exp_str = row.get('Reviewer expertise', '').strip()
                if paper and email and exp_str.isdigit():
                    self_scored_expertise[(paper, email)] = int(exp_str)
                
                # Parse full paper preference
                like_pref = row.get('Would you like to review the full paper?', '').strip().lower() == 'yes'
                if paper and email and like_pref:
                    reviewer_preferences[(paper, email)] = True
    except FileNotFoundError:
        print(f"Error: Reviews file not found: {args.rr_reviews}")
        return

    # Recover missing expertise scores and preferences of upgraded reviews from text dump
    txt_expertise, reviewer_letters, txt_preferences = parse_reviews_txt(args.rr_reviews_txt)
    recovered_count = 0
    for (paper, email), exp in txt_expertise.items():
        if (paper, email) not in self_scored_expertise:
            self_scored_expertise[(paper, email)] = exp
            recovered_count += 1
            
    # Merge recovered text dump preferences
    for (paper, email), pref in txt_preferences.items():
        if (paper, email) not in reviewer_preferences:
            reviewer_preferences[(paper, email)] = pref
            
    if recovered_count > 0:
        print(f"Recovered {recovered_count} upgraded R1 reviews expertise scores and preferences from text dump.")

    # 7. Read baseline scores and apply new self-scored expertise mapping
    print(f"Reading combined scores from {args.scores}")
    scores = {}
    all_scores = {}
    reviewers_in_scores = set()
    valid_pairs = set()
    
    try:
        with open(args.scores, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row['paper']
                reviewer = row['reviewer']
                score = float(row['score'])
                
                # We only consider papers in the R1 advanced set
                if paper not in r1_papers:
                    continue
                    
                reviewers_in_scores.add(reviewer)
                all_scores[(paper, reviewer)] = score
                
                if reviewer in full_reviewers or reviewer in erc_reviewers:
                    # Apply expertise mapping rules
                    if (paper, reviewer) in self_scored_expertise:
                        exp = self_scored_expertise[(paper, reviewer)]
                        if exp == 1:
                            final_score = 0.0 # Treated as conflict
                        elif exp == 2:
                            final_score = score # Fallback
                        elif exp == 3:
                            final_score = 120.0
                        elif exp == 4:
                            final_score = 140.0
                        else:
                            final_score = score
                            
                        # Add weight if they want to review the full paper (only for non-conflicts!)
                        if final_score > 0:
                            want_full = reviewer_preferences.get((paper, reviewer), False)
                            if want_full:
                                final_score += args.like_full_paper_weight
                    else:
                        final_score = score
                        
                    # Apply ad hoc blocked assignments
                    if (str(paper), reviewer.strip().lower()) in blocked_assignments:
                        final_score = 0.0

                    if final_score > 0:
                        scores[(paper, reviewer)] = final_score
                        valid_pairs.add((paper, reviewer))
    except FileNotFoundError:
        print(f"Error: Combined scores file not found: {args.scores}")
        return

    # Ensure all pre-assignments are treated as valid pairs
    for p, email in pre_assignments:
        if (p, email) not in valid_pairs:
            valid_pairs.add((p, email))
            if (p, email) not in scores or scores[(p, email)] == 0:
                scores[(p, email)] = all_scores.get((p, email), 10.0) # Fallback baseline

    # Read TPMS scores for analysis
    tpms_scores_dict = {}
    try:
        print(f"Reading TPMS scores from {args.tpms_scores}")
        with open(args.tpms_scores, 'r', newline='', encoding='utf-8') as f:
            sample = f.read(1024)
            f.seek(0)
            if sample.startswith('paper,reviewer'):
                reader = csv.DictReader(f)
                for row in reader:
                    if row['paper'] in r1_papers:
                        tpms_scores_dict[(row['paper'], row['reviewer'])] = float(row['score'])
            else:
                reader = csv.reader(f)
                for row in reader:
                    if len(row) >= 3 and row[0] in r1_papers:
                        tpms_scores_dict[(row[0], row[1])] = float(row[2])
    except FileNotFoundError:
        print(f"Warning: TPMS scores file not found: {args.tpms_scores}")

    # Read topic scores for analysis
    topic_scores_dict = {}
    try:
        print(f"Reading topic scores from {args.topic_scores}")
        with open(args.topic_scores, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row['paper'] in r1_papers:
                    topic_scores_dict[(row['paper'], row['reviewer'])] = float(row['score'])
    except FileNotFoundError:
        print(f"Warning: Topic scores file not found: {args.topic_scores}")

    # 8. Calculate unconstrained optimal scores for relative scoring
    optimal_scores = {}
    for paper in r1_papers:
        paper_scores = [scores[(paper, r)] for r in reviewers_in_scores if (paper, r) in valid_pairs]
        paper_scores.sort(reverse=True)
        top_scores = paper_scores[:reviews_per_paper]
        optimal_scores[paper] = sum(top_scores) if top_scores else 1.0
        if optimal_scores[paper] == 0:
            optimal_scores[paper] = 1.0

    # 9. Setup OR-Tools Solver
    solver = pywraplp.Solver.CreateSolver('SCIP')
    if not solver:
        print("Error: SCIP solver not available.")
        return

    # Decision Variables
    x = {}
    for paper in r1_papers:
        for reviewer in reviewers_in_scores:
            if (paper, reviewer) in valid_pairs:
                x[(paper, reviewer)] = solver.BoolVar(f'x_{paper}_{reviewer}')

    print(f"Created {len(x)} solver variables.")

    # 10. Add Solver Constraints
    # a. Reviews per paper
    for paper in r1_papers:
        constraint = solver.Constraint(reviews_per_paper, reviews_per_paper)
        for reviewer in reviewers_in_scores:
            if (paper, reviewer) in x:
                constraint.SetCoefficient(x[(paper, reviewer)], 1)

    # b. Max ERC per paper
    for paper in r1_papers:
        constraint = solver.Constraint(0, max_erc_reviews_per_paper)
        for reviewer in erc_reviewers:
            if (paper, reviewer) in x:
                constraint.SetCoefficient(x[(paper, reviewer)], 1)

    # c. Min Senior per paper
    for paper in r1_papers:
        constraint = solver.Constraint(min_senior_reviewers_per_paper, solver.infinity())
        for reviewer in senior_reviewers:
            if (paper, reviewer) in x:
                constraint.SetCoefficient(x[(paper, reviewer)], 1)

    # d. Pre-assignments enforced
    for p, email in pre_assignments:
        if (p, email) in x:
            solver.Add(x[(p, email)] == 1)
        else:
            print(f"Warning: Pre-assignment ({p}, {email}) is not in solver variables!")

    # e. Limit reviewers with expertise 2 per paper
    max_exp2 = args.max_expertise_2_per_paper
    if max_exp2 is not None and max_exp2 >= 0:
        print(f"Adding constraint: max {max_exp2} expertise-2 reviewers per paper")
        for paper in r1_papers:
            exp2_vars = []
            pre_exp2_count = 0
            for reviewer in reviewers_in_scores:
                if (paper, reviewer) in x:
                    if self_scored_expertise.get((paper, reviewer)) == 2:
                        exp2_vars.append(x[(paper, reviewer)])
                        if (paper, reviewer) in pre_assignments:
                            pre_exp2_count += 1
            if exp2_vars:
                limit = max(max_exp2, pre_exp2_count)
                constraint = solver.Constraint(0, limit)
                for var in exp2_vars:
                    constraint.SetCoefficient(var, 1)

    # f. Minimum relative quality per paper
    if args.min_relative_score > 0:
        print(f"Adding minimum relative quality floor constraint: fraction >= {args.min_relative_score}")
        for paper in r1_papers:
            min_score = args.min_relative_score * optimal_scores[paper]
            constraint = solver.Constraint(min_score, solver.infinity())
            for r in reviewers_in_scores:
                if (paper, r) in x:
                    constraint.SetCoefficient(x[(paper, r)], scores[(paper, r)])

    # f. Reviewer load bounds
    num_prior_papers = len(prior_active_papers)
    num_curr_papers = len(r1_papers)
    total_papers = num_prior_papers + num_curr_papers
    total_reviews = total_papers * reviews_per_paper
    max_erc_possible = total_papers * max_erc_reviews_per_paper

    num_full = len(full_reviewers)
    num_erc = len(erc_reviewers)

    # Target total loads across all R1 papers (prior active + current batch)
    target_full_load = total_reviews / (num_full + erc_load_factor * num_erc) if (num_full + erc_load_factor * num_erc) > 0 else 0
    target_erc_load = erc_load_factor * target_full_load

    # Cap ERC load if it exceeds max possible
    if num_erc * target_erc_load > max_erc_possible:
        target_erc_load = max_erc_possible / num_erc if num_erc > 0 else 0
        target_full_load = (total_reviews - num_erc * target_erc_load) / num_full if num_full > 0 else 0

    full_min_l = int(target_full_load)
    if num_prior_papers > 0:
        # Multi-batch assignment mode
        full_max_l = args.max_full_pc_total_load if args.max_full_pc_total_load is not None else full_min_l + 1
        if args.min_full_pc_total_load is not None:
            full_min_l = args.min_full_pc_total_load
            
        erc_min_l = int(target_erc_load)
        erc_max_l = args.max_erc_total_load if args.max_erc_total_load is not None else erc_min_l + 1
        if args.min_erc_total_load is not None:
            erc_min_l = args.min_erc_total_load
    else:
        # Single batch from scratch
        full_max_l = min(full_min_l + 1, max_r1_pc_reviews_per_reviewer)
        full_min_l = min(full_min_l, full_max_l)
        erc_min_l = int(target_erc_load)
        erc_max_l = min(erc_min_l + 1, max_r1_erc_reviews_per_reviewer)
        erc_min_l = min(erc_min_l, erc_max_l)

    print(f"Calculated total load limits across all R1 papers ({total_papers} papers: {num_prior_papers} prior active + {num_curr_papers} current):")
    print(f"  Full PC total load: {full_min_l} to {full_max_l}")
    print(f"  ERC total load:     {erc_min_l} to {erc_max_l}")

    for reviewer in reviewers_in_scores:
        if reviewer in full_reviewers:
            min_tot = full_min_l
            max_tot = full_max_l
        elif reviewer in erc_reviewers:
            min_tot = erc_min_l
            max_tot = erc_max_l
        else:
            continue

        # Apply ad-hoc limits (halved for R1)
        if reviewer in reviewer_limits:
            limit = reviewer_limits[reviewer]
            limit = limit // 2
            max_tot = min(max_tot, limit)
            min_tot = min(min_tot, max_tot)

        prior = reviewer_prior_assigned_count[reviewer]

        # Convert total load limits to limits for new assignments in this batch:
        min_new = max(0, min_tot - prior)
        max_new = max(0, max_tot - prior)

        # Ensure pre-assignments in current batch fit
        pre_count = reviewer_pre_assigned_count[reviewer]
        max_new = max(max_new, pre_count)
        min_new = min(min_new, max_new)

        constraint = solver.Constraint(min_new, max_new)
        for paper in r1_papers:
            if (paper, reviewer) in x:
                constraint.SetCoefficient(x[(paper, reviewer)], 1)

    # g. Enforce at least 1 RR reassignment for Full PC members if requested
    if args.enforce_rr_reassignment:
        print("Adding 'At least 1 RR reassignment' constraint for Full PC reviewers...")
        for reviewer in reviewers_in_scores:
            if reviewer in full_reviewers:
                rr_vars = []
                for paper in r1_papers:
                    if (paper, reviewer) in x:
                        if (paper, reviewer) in self_scored_expertise:
                            rr_vars.append(x[(paper, reviewer)])
                if rr_vars:
                    constraint = solver.Constraint(1, solver.infinity())
                    for var in rr_vars:
                        constraint.SetCoefficient(var, 1)
                else:
                    print(f"  Warning: Full PC reviewer {reviewer} has no valid RR reviews in R1 papers. Skipping match >= 1 constraint.")
    else:
        print("RR continuity prioritized via self-scored expertise boost and preference weights in objective.")

    # 11. Define Objective Function (Maximize relative score)
    objective = solver.Objective()
    print("Objective: Maximize relative score (fraction of optimal)")
    for (paper, reviewer), var in x.items():
        coeff = scores[(paper, reviewer)] / optimal_scores[paper]
        objective.SetCoefficient(var, coeff)
    objective.SetMaximization()

    # 12. Solve
    print("Solving...")
    status = solver.Solve()

    if status == pywraplp.Solver.OPTIMAL or status == pywraplp.Solver.FEASIBLE:
        status_str = "OPTIMAL" if status == pywraplp.Solver.OPTIMAL else "FEASIBLE"
        print(f"Solution found! Status: {status_str}")
        print(f"Total relative score: {solver.Objective().Value():.4f}")

        # 13. Post-Solve Verification
        print("Performing post-solve verification check on pre-assignments...")
        verification_passed = True
        for p, email in pre_assignments:
            if (p, email) not in x or x[(p, email)].solution_value() < 0.5:
                print(f"Error: Pre-assignment for paper {p} and reviewer {email} was modified or lost!")
                verification_passed = False
                
        if verification_passed:
            print(f"Verification successful: All {len(pre_assignments)} pre-existing R1 assignments are perfectly preserved!")
        else:
            raise AssertionError("Post-solve verification failed! Pre-assignments were modified.")

        # 14. Write final assignments
        hotcrp_output_file = args.output
        hotcrp_output_dir = os.path.dirname(hotcrp_output_file)
        if hotcrp_output_dir and not os.path.exists(hotcrp_output_dir):
            os.makedirs(hotcrp_output_dir, exist_ok=True)

        # Write final assignments
        print(f"Writing final assignments to {hotcrp_output_file}")
        with open(hotcrp_output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'email', 'round'])
            if args.clearreview:
                writer.writerow(['all', 'clearreview', 'all', 'R1'])
            
            sorted_papers = sorted(list(r1_papers), key=int)
            for paper in sorted_papers:
                for reviewer in sorted(list(reviewers_in_scores)):
                    if (paper, reviewer) in x and x[(paper, reviewer)].solution_value() > 0.5:
                        writer.writerow([paper, 'primary', reviewer, 'R1'])
                        
        # Write unsubmit commands to a separate file
        unsubmit_file = args.unsubmit_output
        print(f"Writing unsubmit commands to {unsubmit_file}")
        with open(unsubmit_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'email'])
            
            for paper in sorted_papers:
                for reviewer in sorted(list(reviewers_in_scores)):
                    if (paper, reviewer) in x and x[(paper, reviewer)].solution_value() > 0.5:
                        if (paper, reviewer) in self_scored_expertise:
                            writer.writerow([paper, 'unsubmitreview', reviewer])
        print("Done writing assignments and unsubmit commands.")

        # 15. Generate Quality Analyses and stats
        print("\n--- Generating R1 Quality Analyses ---")
        stats_rows = []
        avg_scores = []
        min_scores = []
        ratios = []
        
        rr_reviewers = collections.defaultdict(set)
        for (paper, email) in self_scored_expertise:
            rr_reviewers[paper].add(email)
            
        paper_to_reviewers = collections.defaultdict(list)
        for paper in sorted_papers:
            for reviewer in reviewers_in_scores:
                if (paper, reviewer) in x and x[(paper, reviewer)].solution_value() > 0.5:
                    paper_to_reviewers[paper].append(reviewer)

            assigned = paper_to_reviewers[paper]
            assigned_scores = [scores.get((paper, r), 0.0) for r in assigned]
            
            avg_score = sum(assigned_scores) / len(assigned_scores) if assigned_scores else 0.0
            min_score = min(assigned_scores) if assigned_scores else 0.0
            opt_score = optimal_scores[paper] / reviews_per_paper
            fraction = avg_score / opt_score if opt_score > 0 else 0.0
            
            avg_scores.append(avg_score)
            min_scores.append(min_score)
            ratios.append(fraction)
            
            # Calculate RR matches and matched expertise
            rr_set = rr_reviewers.get(paper, set())
            matched_reviewers = [r for r in assigned if r in rr_set]
            matched_expertise = []
            for r in matched_reviewers:
                exp = self_scored_expertise.get((paper, r))
                if exp is not None:
                    matched_expertise.append(exp)
            matched_expertise.sort(reverse=True)
            
            rr_matches = len(matched_reviewers)
            avg_rr_expertise = sum(matched_expertise) / len(matched_expertise) if matched_expertise else ""
            rr_exp_1 = matched_expertise[0] if len(matched_expertise) >= 1 else ""
            rr_exp_2 = matched_expertise[1] if len(matched_expertise) >= 2 else ""
            rr_exp_3 = matched_expertise[2] if len(matched_expertise) >= 3 else ""
            
            # Calculate expertise of all original RR reviewers (highest to lowest)
            all_rr_expertise = []
            for r in rr_set:
                exp = self_scored_expertise.get((paper, r))
                if exp is not None:
                    all_rr_expertise.append(exp)
            all_rr_expertise.sort(reverse=True)
            
            all_rr_exp_1 = all_rr_expertise[0] if len(all_rr_expertise) >= 1 else ""
            all_rr_exp_2 = all_rr_expertise[1] if len(all_rr_expertise) >= 2 else ""
            all_rr_exp_3 = all_rr_expertise[2] if len(all_rr_expertise) >= 3 else ""
            
            # Get 3rd best TPMS and Topic scores
            tpms_vals = sorted([tpms_scores_dict.get((paper, r), 0.0) for r in reviewers_in_scores], reverse=True)
            topic_vals = sorted([topic_scores_dict.get((paper, r), 0.0) for r in reviewers_in_scores], reverse=True)
            
            tpms_3rd = tpms_vals[2] if len(tpms_vals) >= 3 else 0.0
            topic_3rd = topic_vals[2] if len(topic_vals) >= 3 else 0.0
            
            stats_rows.append([
                paper, 
                avg_score * reviews_per_paper, 
                optimal_scores[paper], 
                fraction, 
                rr_matches, 
                avg_rr_expertise, 
                rr_exp_1, 
                rr_exp_2, 
                rr_exp_3, 
                all_rr_exp_1,
                all_rr_exp_2,
                all_rr_exp_3,
                tpms_3rd, 
                topic_3rd
            ])

        # Write r1-pc-assignment-stats.csv
        stats_file = args.stats_file
        os.makedirs(os.path.dirname(stats_file), exist_ok=True)
        print(f"Writing stats to {stats_file}")
        stats_rows.sort(key=lambda x: x[1]) # Sort by score sum ascending
        
        # Calculate integer percentile (1 to 100) and insert as the second column
        num_papers_stats = len(stats_rows)
        for idx, row in enumerate(stats_rows):
            percentile = int(idx * 100 / num_papers_stats) + 1
            row.insert(1, percentile)
            
        with open(stats_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                'paper', 'percentile', 'actual_score', 'optimal_score', 'fraction', 
                'rr_matches', 'avg_rr_expertise', 'rr_exp_1', 'rr_exp_2', 'rr_exp_3', 
                'all_rr_exp_1', 'all_rr_exp_2', 'all_rr_exp_3',
                'tpms_3rd', 'topic_3rd'
            ])
            for row in stats_rows:
                writer.writerow([
                    row[0], 
                    row[1], 
                    f"{row[2]:.2f}", 
                    f"{row[3]:.2f}", 
                    f"{row[4]:.3f}", 
                    row[5], 
                    f"{row[6]:.2f}" if row[6] != "" else "", 
                    row[7], 
                    row[8], 
                    row[9],
                    row[10],
                    row[11],
                    row[12],
                    f"{row[13]:.3f}", 
                    f"{row[14]:.3f}"
                ])

        # Write HotCRP paper tags (aq, tpms, and private rr->r1 reassignment tags)
        tags_output_file = args.tags_output
        os.makedirs(os.path.dirname(tags_output_file), exist_ok=True)
        print(f"Writing HotCRP tags to {tags_output_file}")
        tag_rows = []
        
        # Clear tags only if requested (avoid clearing previous batches in multi-batch workflows)
        if args.cleartags:
            for tag in ['~~r1_asgn', '~~r1_asgn_ra_0', '~~r1_asgn_ra_1', '~~r1_asgn_ra_2', '~~r1_asgn_ra_3',
                        '~~r1_asgn_ra_A', '~~r1_asgn_ra_B', '~~r1_asgn_ra_C', '~~r1_asgn_ra_D', '~~r1_asgn_ra_E']:
                tag_rows.append(['all', 'cleartag', tag, ''])
            
        for i, row in enumerate(stats_rows):
            paper = row[0]
            percentile = row[1]
            
            # Public decile tags
            decile = int(i * 10 / num_papers_stats) + 1
            tag_rows.append([paper, 'tag', 'aq', decile])
            
            tpms_val = row[13] # Index 13 is now tpms_3rd!
            tpms_tag_value = max(1, round(tpms_val * 100))
            tag_rows.append([paper, 'tag', 'tpms', tpms_tag_value])
            
            # Private RR->R1 reassignment tags
            assigned = paper_to_reviewers[paper]
            rr_set = rr_reviewers.get(paper, set())
            matched_reviewers = [r for r in assigned if r in rr_set]
            rr_matches = len(matched_reviewers)
            
            # Set the unified percentile tag
            tag_rows.append([paper, 'tag', '~~r1_asgn', percentile])
            
            # Set the matches count tag (boolean presence)
            tag_rows.append([paper, 'tag', f"~~r1_asgn_ra_{rr_matches}", ""])
            
            # Set the individual reviewer letter tags
            for reviewer in matched_reviewers:
                letter = reviewer_letters.get((paper, reviewer))
                if letter:
                    tag_rows.append([paper, 'tag', f"~~r1_asgn_ra_{letter}", ""])
            
        with open(tags_output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'tag', 'tag_value'])
            for r in tag_rows:
                writer.writerow(r)

        # Write r1-pc-assignment-context.csv
        context_file = args.context_file
        os.makedirs(os.path.dirname(context_file), exist_ok=True)
        print(f"Writing assignment context to {context_file}")
        context_rows = []
        for paper in sorted_papers:
            for reviewer in sorted(list(reviewers_in_scores)):
                assigned = "O" if (paper, reviewer) in x and x[(paper, reviewer)].solution_value() > 0.5 else "X"
                comb_score = scores.get((paper, reviewer), 0.0)
                tpms_val = tpms_scores_dict.get((paper, reviewer), "")
                tpms_score = f"{tpms_val:.2f}" if tpms_val != "" else ""
                topic_score = f"{topic_scores_dict.get((paper, reviewer), 0.0):.2f}"
                
                info = email_to_info.get(reviewer, {'name': '', 'role': '', 'seniority': 'J', 'field': ''})
                name = info['name']
                role = info['role']
                seniority = info.get('seniority', 'J')
                field = info.get('field', '')
                
                context_rows.append([paper, assigned, role, comb_score, tpms_score, topic_score, seniority, field, name, reviewer])
                
        context_rows.sort(key=lambda x: (int(x[0]), -x[3]))
        headers = ['paper', 'assigned', 'role', 'combined_score', 'tpms_score', 'topic_score', 'seniority', 'field', 'name', 'reviewer']
        widths = [max(len(str(row[i])) for row in context_rows) for i in range(len(headers))]
        with open(context_file, 'w', newline='', encoding='utf-8') as f:
            header_strings = [headers[0]] + [f"{headers[i]:<{widths[i]}}" for i in range(1, 8)] + [headers[8], headers[9]]
            f.write(",".join(header_strings) + "\n")
            for row in context_rows:
                row_strings = [str(row[0])] + [f"{str(row[i]):<{widths[i]}}" for i in range(1, 8)] + [str(row[8]), str(row[9])]
                f.write(",".join(row_strings) + "\n")

        # 16. Compute and Print Decile Summary to Console
        print("\n--- R1 Per-Paper PC Assignment Quality Deciles ---")
        deciles_avg = get_deciles(avg_scores)
        deciles_min = get_deciles(min_scores)
        deciles_ratio = get_deciles(ratios)
        print("Average reviewer scores: " + " ".join(f"{x:.1f}" for x in deciles_avg))
        print("Minimum reviewer scores: " + " ".join(f"{x:.1f}" for x in deciles_min))
        print("Average/optimal ratios:  " + " ".join(f"{x:.2f}" for x in deciles_ratio))
        
        optimal_count = sum(1 for r in ratios if r >= 0.999)
        percent_optimal = (optimal_count / len(ratios)) * 100 if ratios else 0
        print(f"Papers with optimal assignment: {percent_optimal:.1f}%")

        print("\n--- R1 Per-Reviewer PC Assignment Quality Deciles ---")
        reviewer_avg_scores = []
        reviewer_min_scores = []
        reviewer_ratios = []
        
        reviewer_to_papers = collections.defaultdict(list)
        reviewer_to_all_scores = collections.defaultdict(list)
        for (paper, reviewer), score in scores.items():
            reviewer_to_all_scores[reviewer].append(score)
            if (paper, reviewer) in x and x[(paper, reviewer)].solution_value() > 0.5:
                reviewer_to_papers[reviewer].append(paper)
                
        for reviewer in sorted(list(reviewers_in_scores)):
            assigned_papers = reviewer_to_papers[reviewer]
            if not assigned_papers:
                continue
                
            assigned_scores = [scores.get((paper, reviewer), 0.0) for paper in assigned_papers]
            avg_score = sum(assigned_scores) / len(assigned_scores)
            min_score = min(assigned_scores)
            
            all_reviewer_scores = reviewer_to_all_scores.get(reviewer, [])
            top_n = sorted(all_reviewer_scores, reverse=True)[:len(assigned_papers)]
            optimal_score = sum(top_n) / len(top_n) if top_n else 1.0
            if optimal_score == 0:
                optimal_score = 1.0
                
            reviewer_avg_scores.append(avg_score)
            reviewer_min_scores.append(min_score)
            reviewer_ratios.append(avg_score / optimal_score)
            
        deciles_rev_avg = get_deciles(reviewer_avg_scores)
        deciles_rev_min = get_deciles(reviewer_min_scores)
        deciles_rev_ratio = get_deciles(reviewer_ratios)
        print("Average reviewer scores: " + " ".join(f"{x:.1f}" for x in deciles_rev_avg))
        print("Minimum reviewer scores: " + " ".join(f"{x:.1f}" for x in deciles_rev_min))
        print("Average/optimal ratios:  " + " ".join(f"{x:.2f}" for x in deciles_rev_ratio))

        # 17. Compute and Print RR to R1 Reviewer Continuity Histograms
        import statistics
        print("\n--- RR to R1 Reviewer Continuity & Expertise Stats ---")
        
        # Pools of expertise scores for matches 1, 2, 3
        pools_with = {1: [], 2: [], 3: []}
        pools_without = {1: [], 2: [], 3: []}
        
        counts_with = {i: 0 for i in range(4)}
        counts_without = {i: 0 for i in range(4)}
        
        rr_reviewers = collections.defaultdict(set)
        for (paper, email) in self_scored_expertise:
            rr_reviewers[paper].add(email)
            
        for paper in sorted_papers:
            final_set = set(paper_to_reviewers[paper])
            pre_set = set(pre_assigned_papers[paper])
            rr_set = rr_reviewers.get(paper, set())
            
            # WITH pre-assignments (Full R1 assignment list)
            matches_with = final_set.intersection(rr_set)
            m_count_with = len(matches_with)
            counts_with[m_count_with] += 1
            if m_count_with in pools_with:
                for email in matches_with:
                    exp = self_scored_expertise.get((paper, email))
                    if exp is not None:
                        pools_with[m_count_with].append(exp)
                        
            # WITHOUT pre-assignments (New assignments only)
            new_set = final_set - pre_set
            matches_without = new_set.intersection(rr_set)
            m_count_without = len(matches_without)
            counts_without[m_count_without] += 1
            if m_count_without in pools_without:
                for email in matches_without:
                    exp = self_scored_expertise.get((paper, email))
                    if exp is not None:
                        pools_without[m_count_without].append(exp)
                        
        def format_stats(scores_list):
            if not scores_list:
                return "N/A"
            avg_val = sum(scores_list) / len(scores_list)
            med_val = statistics.median(scores_list)
            min_val = min(scores_list)
            max_val = max(scores_list)
            return f"avg: {avg_val:.2f}, med: {med_val:.1f}, min: {min_val}, max: {max_val}"
            
        total_papers_analyzed = len(sorted_papers)
        
        print(f"\n1. WITH Pre-Assignments Included (Full R1 Assignment List)")
        print(f"Total papers analyzed: {total_papers_analyzed}")
        print(f"{'Matches':<10} {'Papers':<8} {'Percentage':<10} {'Expertise Statistics'}")
        for i in range(4):
            count = counts_with[i]
            pct = (count / total_papers_analyzed) * 100
            stats_str = format_stats(pools_with[i]) if i > 0 else "N/A (0 matches)"
            print(f"{i:<10} {count:<8} {pct:<10.1f}% {stats_str}")
            
        print(f"\n2. WITHOUT Pre-Assignments Included (New Assignments Only)")
        print(f"Total papers analyzed: {total_papers_analyzed}")
        print(f"{'Matches':<10} {'Papers':<8} {'Percentage':<10} {'Expertise Statistics'}")
        for i in range(4):
            count = counts_without[i]
            pct = (count / total_papers_analyzed) * 100
            stats_str = format_stats(pools_without[i]) if i > 0 else "N/A (0 matches)"
            print(f"{i:<10} {count:<8} {pct:<10.1f}% {stats_str}")

        # 18. Compute and Print PC and ERC Reviewer Load Distributions
        print(f"\n--- PC and ERC Reviewer Load Distributions (Batch '{args.batch}') ---")
        full_pc_loads = collections.defaultdict(int)
        erc_loads = collections.defaultdict(int)
        exception_loads = {}
        
        full_pc_total_loads = collections.defaultdict(int)
        erc_total_loads = collections.defaultdict(int)
        exception_total_loads = {}
        
        for reviewer in sorted(list(reviewers_in_scores)):
            assigned_papers = reviewer_to_papers[reviewer]
            count = len(assigned_papers)
            prior = reviewer_prior_assigned_count[reviewer]
            tot = count + prior
            
            if reviewer in reviewer_limits:
                exception_loads[reviewer] = count
                exception_total_loads[reviewer] = tot
            elif reviewer in full_reviewers:
                full_pc_loads[count] += 1
                full_pc_total_loads[tot] += 1
            elif reviewer in erc_reviewers:
                erc_loads[count] += 1
                erc_total_loads[tot] += 1
                
        print(f"Full PC assignments in Batch '{args.batch}' (excluding exceptions):")
        for count in sorted(full_pc_loads.keys()):
            bar = '*' * full_pc_loads[count]
            print(f"  {count} assignments: {full_pc_loads[count]} reviewers {bar}")
            
        print(f"\nERC assignments in Batch '{args.batch}' (excluding exceptions):")
        for count in sorted(erc_loads.keys()):
            bar = '*' * erc_loads[count]
            print(f"  {count} assignments: {erc_loads[count]} reviewers {bar}")
            
        if exception_loads:
            print(f"\nExceptions in Batch '{args.batch}':")
            for email in sorted(exception_loads.keys()):
                name = email_to_info.get(email, {'name': email})['name']
                print(f"  {name} ({email}): {exception_loads[email]} assignments")

        if args.prior_assignments:
            print("\n--- Combined Total Reviewer Load Distributions (Prior + Current Batch) ---")
            print("Full PC total assignments across all active R1 papers (excluding exceptions):")
            for count in sorted(full_pc_total_loads.keys()):
                bar = '*' * full_pc_total_loads[count]
                print(f"  {count} total assignments: {full_pc_total_loads[count]} reviewers {bar}")
                
            print("\nERC total assignments across all active R1 papers (excluding exceptions):")
            for count in sorted(erc_total_loads.keys()):
                bar = '*' * erc_total_loads[count]
                print(f"  {count} total assignments: {erc_total_loads[count]} reviewers {bar}")
                
            if exception_total_loads:
                print("\nExceptions total assignments:")
                for email in sorted(exception_total_loads.keys()):
                    name = email_to_info.get(email, {'name': email})['name']
                    print(f"  {name} ({email}): {exception_total_loads[email]} total assignments (limit {reviewer_limits[email]})")

        # 19. Compute and Print Reviewer-Perspective RR to R1 Reassignments (Continuity Histograms)
        print("\n--- Reviewer-Perspective RR to R1 Reassignments ---")
        full_pc_reassigns = collections.Counter()
        erc_reassigns = collections.Counter()
        exception_reassigns = {}
        
        # Build mapping of reviewer -> RR papers
        reviewer_rr_papers = collections.defaultdict(set)
        for (paper, email) in self_scored_expertise:
            reviewer_rr_papers[email].add(paper)
            
        for reviewer in sorted(list(reviewers_in_scores)):
            assigned_r1 = set(reviewer_to_papers[reviewer])
            if not assigned_r1:
                continue
            rr_papers = reviewer_rr_papers[reviewer]
            matches = len(assigned_r1.intersection(rr_papers))
            
            if reviewer in reviewer_limits:
                exception_reassigns[reviewer] = matches
            elif reviewer in full_reviewers:
                full_pc_reassigns[matches] += 1
            elif reviewer in erc_reviewers:
                erc_reassigns[matches] += 1
                
        print("Full PC Reviewer RR->R1 Reassignments (excluding exceptions):")
        print(f"  {'Matches':<10} {'Reviewers':<10} {'Bar'}")
        for i in range(max_r1_pc_reviews_per_reviewer + 1):
            count = full_pc_reassigns[i]
            bar = '*' * count
            print(f"  {i:<10} {count:<10} {bar}")
            
        print("\nERC Reviewer RR->R1 Reassignments (excluding exceptions):")
        print(f"  {'Matches':<10} {'Reviewers':<10} {'Bar'}")
        for i in range(max_r1_erc_reviews_per_reviewer + 1):
            count = erc_reassigns[i]
            bar = '*' * count
            print(f"  {i:<10} {count:<10} {bar}")
            
        if exception_reassigns:
            print("\nExceptions:")
            for email in sorted(exception_reassigns.keys()):
                name = email_to_info.get(email, {'name': email})['name']
                print(f"  {name} ({email}): {exception_reassigns[email]} matches")

        # Print names of Full PC reviewers with 0 reassignments
        zero_match_reviewers = []
        for reviewer in sorted(list(reviewers_in_scores)):
            if reviewer in reviewer_limits:
                continue
            if reviewer in full_reviewers:
                assigned_r1 = set(reviewer_to_papers[reviewer])
                if not assigned_r1:
                    continue
                rr_papers = reviewer_rr_papers[reviewer]
                matches = len(assigned_r1.intersection(rr_papers))
                if matches == 0:
                    name = email_to_info.get(reviewer, {'name': reviewer})['name']
                    
                    # Calculate why they have 0 matches
                    advanced_rr_papers = [p for p in rr_papers if p in r1_papers]
                    advanced_count = len(advanced_rr_papers)
                    if advanced_count == 0:
                        reason = f"0 of their original RR reviews advanced to R1"
                    else:
                        conflicts_count = sum(1 for p in advanced_rr_papers if self_scored_expertise.get((p, reviewer)) == 1)
                        if conflicts_count == advanced_count:
                            reason = f"{advanced_count} RR review(s) advanced, but all were conflicts/expertise 1"
                        else:
                            reason = f"{advanced_count} RR review(s) advanced, but load constraints/limits prevented assignment"
                    zero_match_reviewers.append((name, reviewer, reason))
                    
        if zero_match_reviewers:
            print("\nFull PC Reviewers with 0 matches:")
            for name, email, reason in zero_match_reviewers:
                print(f"  {name} ({email}) - {reason}")

    else:
        print(f"Error: Solver failed with status {status}")

if __name__ == '__main__':
    main()
