import csv
import os
import zipfile
import re
import argparse

def parse_zip_rounds(zip_path):
    review_to_round = {}
    if not os.path.exists(zip_path):
        print(f"Warning: Zip file not found at {zip_path}")
        return review_to_round

    pattern = re.compile(r"^Review #(\d+[A-Z]+)\s+\[([^\]]+)\]")
    with zipfile.ZipFile(zip_path, 'r') as z:
        for filename in z.namelist():
            if filename.endswith('.txt'):
                try:
                    content = z.read(filename).decode('utf-8', errors='ignore')
                    lines = content.split('\n')
                    for line in lines:
                        match = pattern.match(line.strip())
                        if match:
                            review_id = match.group(1)
                            round_name = match.group(2)
                            review_to_round[review_id] = round_name
                except Exception as e:
                    print(f"Warning: Error reading {filename} from zip: {e}")
    return review_to_round

def parse_pc_assignments(pcassignments_file):
    assignments = {}
    if not os.path.exists(pcassignments_file):
        print(f"Warning: PC assignments file not found at {pcassignments_file}")
        return assignments

    with open(pcassignments_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper = row.get('paper')
            email = row.get('email')
            action = row.get('action')
            round_val = row.get('round')
            if paper and email and action:
                assignments[(paper, email)] = (action, round_val)
    return assignments

def compute_percentiles(paper_scores):
    values = list(paper_scores.values())
    if not values:
        return {}
    
    total_papers = len(values)
    val_to_pct = {}
    
    for val in set(values):
        # Count how many papers have value < current val, and how many are equal
        count_lt = sum(1 for v in values if v < val)
        count_eq = sum(1 for v in values if v == val)
        midpoint = count_lt + (count_eq + 1) / 2
        pct = int(round(midpoint / total_papers * 100))
        if pct == 0:
            pct = 1
        if pct > 100:
            pct = 100
        val_to_pct[val] = pct
        
    return val_to_pct

def main():
    parser = argparse.ArgumentParser(description="Analyze full reviews and produce paper percentiles for HotCRP.")
    parser.add_argument("--reviews", default="data/from-hotcrp/asplos27-sep-reviews.csv", help="Path to reviews CSV file")
    parser.add_argument("--pcassignments", default="data/from-hotcrp/asplos27-sep-pcassignments.csv", help="Path to pcassignments CSV file")
    parser.add_argument("--reviews-zip", default="data/from-hotcrp/asplos27-sep-reviews.zip", help="Path to reviews ZIP file")
    parser.add_argument("--output", default="data/to-hotcrp/asplos-27-sep-fullreview-paperranks.csv", help="Path to output CSV file")
    args = parser.parse_args()

    # Load cross-checking sources
    review_to_round_zip = parse_zip_rounds(args.reviews_zip)
    pcassignments_file = args.pcassignments
    if not os.path.exists(pcassignments_file):
        fallback = "../assignments/data/to-hotcrp/asplos27-sep-r1-pc-assignments.csv"
        if os.path.exists(fallback):
            pcassignments_file = fallback
    pc_assignments = parse_pc_assignments(pcassignments_file)

    # Read reviews and filter for full reviews
    paper_reviews = {} # paper -> list of (merit, expertise, confidence)
    
    if not os.path.exists(args.reviews):
        print(f"Error: Reviews file not found at {args.reviews}")
        return

    with open(args.reviews, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper = row['paper']
            email = row['email']
            review_id = row['review']
            
            merit_str = row.get('Overall Merit', '').strip()
            exp_str = row.get('Reviewer expertise', '').strip()
            conf_str = (row.get('Confidence (Full review)') or row.get('Reviewer confidence') or '').strip()
            
            # Determine if this is a full review using cross-checking
            zip_round = review_to_round_zip.get(review_id)
            assignment_action, assignment_round = pc_assignments.get((paper, email), (None, None))
            
            is_full_review = False
            
            # Condition A: Zip file round is R1 or R2 or MF
            if zip_round in ['R1', 'R2', 'MF']:
                is_full_review = True
            # Condition B: PC assignments round is R1 or R2, and action is review
            elif assignment_round in ['R1', 'R2'] and assignment_action in ['primaryreview', 'secondaryreview', 'pcreview', 'primary', 'secondary']:
                is_full_review = True
            # Condition C: Overall Merit is filled out and not 'None' or empty
            elif merit_str and merit_str != 'None':
                is_full_review = True

            if is_full_review:
                # We require Overall Merit to calculate scores
                if not merit_str or merit_str == 'None':
                    print(f"Warning: Paper {paper}, Review {review_id} by {email} identified as full review, but Overall Merit is missing. Skipping.")
                    continue
                
                merit = int(merit_str)
                exp = int(exp_str) if (exp_str and exp_str != 'None') else 3
                conf = int(conf_str) if (conf_str and conf_str != 'None') else 3
                
                if paper not in paper_reviews:
                    paper_reviews[paper] = []
                paper_reviews[paper].append((merit, exp, conf))

    # Compute weighted score for each paper
    paper_scores = {}
    for paper, reviews in paper_reviews.items():
        weighted_sum = 0
        total_weight = 0
        for merit, exp, conf in reviews:
            weight = exp + conf
            weighted_sum += merit * weight
            total_weight += weight
            
        if total_weight > 0:
            paper_scores[paper] = weighted_sum / total_weight

    # Compute percentiles and rescale to 70-100
    paper_percentiles = {}
    val_to_pct = compute_percentiles(paper_scores)
    for paper, score in paper_scores.items():
        pct_val = val_to_pct[score]
        # Rescale from 1-100 to 70-100
        rescaled_pct = int(round(70 + (pct_val - 1) * 30 / 99))
        paper_percentiles[paper] = rescaled_pct

    # Write output ranks file
    output_dir = os.path.dirname(args.output)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
        
    tag_name = 'pctl-fr'
    thinking_papers = []
    spread_counts = {}
    with open(args.output, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['paper', 'action', 'tag', 'tag_value'])
        # Clear tags for all papers first (removing any prior :thinking: tags from RR)
        writer.writerow(['all', 'cleartag', tag_name, ''])
        writer.writerow(['all', 'cleartag', ':thinking:', ''])
        
        # Sort papers by ID or by rank? Writing in sorted order of paper ID is standard
        for paper in sorted(paper_percentiles.keys(), key=int):
            pct_val = paper_percentiles[paper]
            writer.writerow([paper, 'tag', tag_name, str(pct_val)])

            merits = [merit for merit, _, _ in paper_reviews[paper]]
            if len(merits) >= 2:
                spread = max(merits) - min(merits)
                spread_counts[spread] = spread_counts.get(spread, 0) + 1
                if spread >= 2:
                    writer.writerow([paper, 'tag', ':thinking:', ''])
                    thinking_papers.append(paper)

    print(f"Successfully analyzed {len(paper_scores)} papers.")
    print(f"Tagged {len(thinking_papers)} papers with :thinking: (Overall Merit spread >= 2).")
    for spread in sorted(spread_counts.keys()):
        print(f"  spread {spread}: {spread_counts[spread]} papers")
    print(f"Output saved to {args.output}")

if __name__ == '__main__':
    main()
