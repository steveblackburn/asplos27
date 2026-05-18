import csv
from collections import defaultdict
import os

def main():
    # Paths relative to assignments directory
    advance_file = "../reviews/data/from-hotcrp/asplos27-apr-data-vc-rr-advance.csv"
    reviews_file = "../reviews/data/from-hotcrp/asplos27-apr-reviews.csv"
    pcinfo_file = "data/from-hotcrp/asplos27-apr-pcinfo.csv"
    output_file = "data/to-hotcrp/asplos27-apr-rr-expertise.csv"
    paperranks_file = "../reviews/data/to-hotcrp/asplos27-apr-paperranks.csv"

    if not os.path.exists(advance_file):
        print(f"Error: File not found: {advance_file}")
        return
    if not os.path.exists(reviews_file):
        print(f"Error: File not found: {reviews_file}")
        return
    if not os.path.exists(pcinfo_file):
        print(f"Error: File not found: {pcinfo_file}")
        return

    # Load PC info to identify roles
    reviewer_roles = {} # email -> 'full_pc' or 'erc'
    with open(pcinfo_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            email = row['email']
            tags = row.get('tags', '')
            if 'apr pc-full' in tags:
                reviewer_roles[email] = 'full_pc'
            elif 'apr erc' in tags:
                reviewer_roles[email] = 'erc'

    # Load papers to consider
    advance_papers = []
    with open(advance_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            advance_papers.append(row['ID'])

    # Load reviews
    paper_reviews = defaultdict(list)
    with open(reviews_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper_reviews[row['paper']].append(row)

    # Load pctl scores
    paper_pctl = {}
    if os.path.exists(paperranks_file):
        with open(paperranks_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row['action'] == 'tag' and row['tag'] == 'pctl':
                    paper = row['paper']
                    val = row['tag_value']
                    try:
                        paper_pctl[paper] = int(val)
                    except ValueError:
                        pass
    else:
        print(f"Warning: paperranks file not found: {paperranks_file}")

    # Sort papers by ID
    advance_papers.sort(key=int)

    categories = ['exp4', 'exp3', 'exp4_yes', 'exp3_yes', 'exp4_or_3_yes', 'exp4_or_3']
    roles = ['full_pc', 'erc']
    
    # Histograms structure: histograms[role][category][count] = number of papers
    histograms = {role: {cat: defaultdict(int) for cat in categories} for role in roles}
    combined_histograms = {cat: defaultdict(int) for cat in categories}

    tag_rows = []

    print(f"{'Paper':<6} {'Exp 4':<6} {'Exp 3':<6} {'Exp 4+Yes':<10} {'Exp 3+Yes':<10} {'E4/3+Yes':<10} {'E4/3':<10}")
    
    for paper_id in advance_papers:
        reviews = paper_reviews.get(paper_id, [])
        
        c_exp4 = 0
        c_exp3 = 0
        c_exp4_yes = 0
        c_exp3_yes = 0
        c_exp4_or_3_yes = 0
        c_exp4_or_3 = 0
        
        counts = {role: {cat: 0 for cat in categories} for role in roles}
        
        for r in reviews:
            email = r.get('email', '')
            role = reviewer_roles.get(email)
            
            exp_str = r.get('Reviewer expertise', '').strip()
            want_str = r.get('Would you like to review the full paper?', '').strip().lower()
            
            exp = 0
            if exp_str.isdigit():
                exp = int(exp_str)
                
            yes = want_str == 'yes'
            
            if exp == 4:
                c_exp4 += 1
                c_exp4_or_3 += 1
                if yes:
                    c_exp4_yes += 1
                    c_exp4_or_3_yes += 1
            elif exp == 3:
                c_exp3 += 1
                c_exp4_or_3 += 1
                if yes:
                    c_exp3_yes += 1
                    c_exp4_or_3_yes += 1
                    
            if role in roles:
                if exp == 4:
                    counts[role]['exp4'] += 1
                    counts[role]['exp4_or_3'] += 1
                    if yes:
                        counts[role]['exp4_yes'] += 1
                        counts[role]['exp4_or_3_yes'] += 1
                elif exp == 3:
                    counts[role]['exp3'] += 1
                    counts[role]['exp4_or_3'] += 1
                    if yes:
                        counts[role]['exp3_yes'] += 1
                        counts[role]['exp4_or_3_yes'] += 1
                    
        print(f"{paper_id:<6} {c_exp4:<6} {c_exp3:<6} {c_exp4_yes:<10} {c_exp3_yes:<10} {c_exp4_or_3_yes:<10} {c_exp4_or_3:<10}")
        
        for role in roles:
            for cat in categories:
                histograms[role][cat][counts[role][cat]] += 1
                
        for cat in categories:
            combined_count = counts['full_pc'][cat] + counts['erc'][cat]
            combined_histograms[cat][combined_count] += 1
            
        combined_exp4_or_3 = counts['full_pc']['exp4_or_3'] + counts['erc']['exp4_or_3']
        if combined_exp4_or_3 < 3:
            value = 3 - combined_exp4_or_3
            tag_rows.append([paper_id, 'tag', '~~r1-needed-exp', value])

    total_papers = len(advance_papers)

    for role in roles:
        print(f"\n{'='*20} Summary Histograms for {role.upper()} {'='*20}")
        for cat in categories:
            print(f"\nCategory: {cat}")
            print(f"{'Count':<6} {'Papers':<6} {'Percentage':<10}")
            max_count = max(histograms[role][cat].keys()) if histograms[role][cat] else 0
            limit = max(3, max_count)
            for i in range(limit + 1):
                count = histograms[role][cat][i]
                pct = (count / total_papers) * 100 if total_papers > 0 else 0
                pct_int = int(round(pct))
                print(f"{i:<6} {count:<6} {pct_int}%")

    print(f"\n{'='*20} Summary Histograms for COMBINED (PC+ERC) {'='*20}")
    for cat in categories:
        print(f"\nCategory: {cat}")
        print(f"{'Count':<6} {'Papers':<6} {'Percentage':<10}")
        max_count = max(combined_histograms[cat].keys()) if combined_histograms[cat] else 0
        limit = max(3, max_count)
        for i in range(limit + 1):
            count = combined_histograms[cat][i]
            pct = (count / total_papers) * 100 if total_papers > 0 else 0
            pct_int = int(round(pct))
            print(f"{i:<6} {count:<6} {pct_int}%")

    # Write tags file
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['paper', 'action', 'tag', 'tag_value'])
        writer.writerows(tag_rows)
    print(f"\nOutput written to {output_file}")

    # --- New Assignment Logic ---
    reviewer_candidates = defaultdict(list)
    
    for paper_id in advance_papers:
        # Filter by pctl score
        pctl = paper_pctl.get(paper_id, 0)
        if pctl <= 80:
            continue
            
        reviews = paper_reviews.get(paper_id, [])
        for r in reviews:
            email = r.get('email', '')
            role = reviewer_roles.get(email)
            
            if role == 'full_pc':
                exp_str = r.get('Reviewer expertise', '').strip()
                want_str = r.get('Would you like to review the full paper?', '').strip().lower()
                
                exp = 0
                if exp_str.isdigit():
                    exp = int(exp_str)
                    
                yes = want_str == 'yes'
                
                if exp in [3, 4]:
                    score = 0
                    if exp == 4 and yes:
                        score = 4
                    elif exp == 3 and yes:
                        score = 3
                    elif exp == 4:
                        score = 2
                    elif exp == 3:
                        score = 1
                        
                    reviewer_candidates[email].append((paper_id, score))

    for email in reviewer_candidates:
        reviewer_candidates[email].sort(key=lambda x: x[1], reverse=True)
        
    reviewer_load = defaultdict(int)
    paper_load = defaultdict(int)
    r1_assignments = []
    
    sorted_reviewers = sorted(reviewer_candidates.keys())
    
    for email in sorted_reviewers:
        candidates = reviewer_candidates[email]
        assigned_count = 0
        for paper_id, score in candidates:
            if assigned_count >= 2:
                break
            if paper_load[paper_id] < 3:
                r1_assignments.append([paper_id, 'unsubmitreview', email])
                r1_assignments.append([paper_id, 'primary', email, 'R1'])
                paper_load[paper_id] += 1
                assigned_count += 1
                reviewer_load[email] += 1

    # Output file
    r1_output_file = "data/to-hotcrp/asplos27-apr-rr-to-r1-1.csv"
    os.makedirs(os.path.dirname(r1_output_file), exist_ok=True)
    with open(r1_output_file, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['paper', 'action', 'email', 'round'])
        writer.writerows(r1_assignments)
    print(f"\nR1 assignments written to {r1_output_file}")

    # Summaries
    print(f"\n{'='*20} R1 Assignment Summary {'='*20}")
    
    # Paper histogram
    paper_hist = defaultdict(int)
    for paper_id in advance_papers:
        load = paper_load[paper_id]
        paper_hist[load] += 1
        
    print("\nPapers receiving reviews:")
    for i in range(4):
        print(f"{i} reviews: {paper_hist[i]} papers")
        
    # Reviewer histogram
    all_full_pc = [email for email, role in reviewer_roles.items() if role == 'full_pc']
    rev_hist = defaultdict(int)
    for email in all_full_pc:
        load = reviewer_load[email]
        rev_hist[load] += 1
        
    print("\nFull PC reviewers receiving assignments:")
    for i in range(3):
        print(f"{i} assignments: {rev_hist[i]} reviewers")

if __name__ == '__main__':
    main()
