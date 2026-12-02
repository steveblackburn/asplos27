import csv
import os
import argparse
import zipfile
import re
from collections import defaultdict, Counter

def load_assignments(assignments_path):
    """
    Loads reviewer assignments from the CSV file.
    Returns a dict mapping paper ID to a set of assigned reviewer emails.
    """
    assignments = defaultdict(set)
    if not os.path.exists(assignments_path):
        print(f"Error: Assignments file not found at {assignments_path}")
        return assignments

    with open(assignments_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            action = row.get("action", "").strip()
            paper = row.get("paper", "").strip()
            email = row.get("email", "").strip().lower()
            round_val = row.get("round", "").strip()
            # Only count primary R1 assignments for specific papers
            if action == 'primaryreview' and round_val == 'R1' and paper != 'all' and email != 'all' and paper:
                assignments[paper].add(email)
    return assignments

def load_r1_and_r2_assignments(assignments_path):
    """
    Loads R1/RR and R2 assignments from assignments file.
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
            email = row.get("email", "").strip().lower()
            round_val = row.get("round", "").strip()
            
            if not paper or not email or paper == 'all' or email == 'all':
                continue
            
            if action == 'primaryreview':
                target_round = 'R1' if paper in papers_with_r1 else 'RR'
                if round_val == target_round:
                    r1_assignments[paper].add(email)
                elif round_val == 'R2':
                    r2_assignments[paper].add(email)
    return r1_assignments, r2_assignments

def load_meta_assignments(assignments_path):
    """
    Loads meta review assignments from assignments file.
    """
    meta_assignments = defaultdict(set)
    if not os.path.exists(assignments_path):
        return meta_assignments
    with open(assignments_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            action = row.get("action", "").strip()
            paper = row.get("paper", "").strip()
            email = row.get("email", "").strip().lower()
            if action == 'metareview' and paper and email and paper != 'all' and email != 'all':
                meta_assignments[paper].add(email)
    return meta_assignments

def load_all_completed_reviews(reviews_path, r1_assignments, r2_assignments):
    """
    Loads completed R1/RR and R2 reviews.
    """
    completed_r1_expertise = defaultdict(list)
    completed_r1_confidence = defaultdict(list)
    completed_r1_emails = defaultdict(set)

    completed_r2_expertise = defaultdict(list)
    completed_r2_confidence = defaultdict(list)
    completed_r2_emails = defaultdict(set)

    if not os.path.exists(reviews_path):
        print(f"Error: Reviews file not found at {reviews_path}")
        return (completed_r1_expertise, completed_r1_confidence, completed_r1_emails,
                completed_r2_expertise, completed_r2_confidence, completed_r2_emails)

    with open(reviews_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper = row.get("paper", "").strip()
            email = row.get("email", "").strip().lower()
            
            # Check overall merit (full reviews only; exclude RR reviews)
            overall_merit = row.get("Overall Merit", "").strip()
            expertise_str = row.get("Reviewer expertise", "").strip()
            confidence_str = row.get("Confidence (Full review)", "").strip() or row.get("Reviewer confidence", "").strip() or row.get("Confidence", "").strip()
            
            if not paper or not email or paper == 'all' or email == 'all':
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

                # Determine if this is R2 review or R1/RR review based on assignments
                is_r2 = (email in r2_assignments.get(paper, set()))
                
                if is_r2:
                    if expertise is not None:
                        completed_r2_expertise[paper].append((email, expertise))
                    if confidence is not None:
                        completed_r2_confidence[paper].append((email, confidence))
                    completed_r2_emails[paper].add(email)
                else:
                    if expertise is not None:
                        completed_r1_expertise[paper].append((email, expertise))
                    if confidence is not None:
                        completed_r1_confidence[paper].append((email, confidence))
                    completed_r1_emails[paper].add(email)

    return (completed_r1_expertise, completed_r1_confidence, completed_r1_emails,
            completed_r2_expertise, completed_r2_confidence, completed_r2_emails)

def print_histogram(hist, total_papers, title):
    print(f"\n{title} (Total Papers: {total_papers}):")
    if total_papers == 0:
        print("  No papers.")
        return
    max_key = max(hist.keys()) if hist else 0
    for i in range(max_key + 1):
        papers_list = hist.get(i, [])
        count = len(papers_list)
        pct = (count / total_papers) * 100
        
        # Take a sample of 5 papers, sorted numerically/alphabetically
        sorted_papers = sorted(papers_list, key=lambda p: int(p) if p.isdigit() else p)
        sample = sorted_papers[:5]
        sample_str = ", ".join(sample)
        if count > 5:
            sample_str += ", ..."
        
        sample_part = f" [Sample papers: {sample_str}]" if count > 0 else ""
        print(f"  {i} reviews: {count:4d} papers ({pct:6.2f}%){sample_part}")

def analyze_subset(papers, completed_expertise, completed_confidence, label):
    total = len(papers)
    
    # Expertise histograms
    hist_exp_4 = defaultdict(list)
    hist_exp_3_4 = defaultdict(list)
    for paper in papers:
        reviews = completed_expertise.get(paper, [])
        count_4 = sum(1 for _, exp in reviews if exp == 4)
        count_3_4 = sum(1 for _, exp in reviews if exp >= 3)
        hist_exp_4[count_4].append(paper)
        hist_exp_3_4[count_3_4].append(paper)

    # Confidence histograms (3-point scale: 1=Low, 2=Neutral, 3=High)
    hist_conf_3 = defaultdict(list)
    hist_conf_2_3 = defaultdict(list)
    for paper in papers:
        reviews = completed_confidence.get(paper, [])
        count_3 = sum(1 for _, conf in reviews if conf >= 3)
        count_2_3 = sum(1 for _, conf in reviews if conf >= 2)
        hist_conf_3[count_3].append(paper)
        hist_conf_2_3[count_2_3].append(paper)

    print_histogram(hist_exp_4, total, f"Histogram of reviews with 4/4 expertise - {label}")
    print_histogram(hist_exp_3_4, total, f"Histogram of reviews with 3/4 or 4/4 expertise - {label}")
    print_histogram(hist_conf_3, total, f"Histogram of reviews with 3/3 (High) confidence - {label}")
    print_histogram(hist_conf_2_3, total, f"Histogram of reviews with 2/3 or 3/3 (Neutral/High) confidence - {label}")

def save_hotcrp_tags(output_path, all_papers, completed_r1_expertise, completed_r1_confidence,
                     completed_r2_expertise, completed_r2_confidence,
                     r2_insufficient_set, reviews_sufficient_set, needs_additional_reviews_set):
    """
    Saves the average expertise and confidence tags and status tags (r2-insufficient,
    reviews-sufficient, needs-additional-reviews) for all papers to a HotCRP-compatible CSV file.
    """
    # Ensure directory exists
    dir_name = os.path.dirname(output_path)
    if dir_name and not os.path.exists(dir_name):
        os.makedirs(dir_name, exist_ok=True)
        
    try:
        with open(output_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['paper', 'action', 'tag', 'tag_value'])
            writer.writerow(['all', 'cleartag', '~~rev_exp', ''])
            writer.writerow(['all', 'cleartag', '~~rev_conf', ''])
            writer.writerow(['all', 'cleartag', 'reviews-complete', ''])
            writer.writerow(['all', 'cleartag', 'reviews-sufficient', ''])
            writer.writerow(['all', 'cleartag', 'needs-r2', ''])
            writer.writerow(['all', 'cleartag', 'needs-additional-reviews', ''])
            writer.writerow(['all', 'cleartag', 'r2-insufficient', ''])
            
            # Sort papers numerically
            sorted_papers = sorted(all_papers, key=lambda p: int(p) if p.isdigit() else p)
            
            for paper in sorted_papers:
                exp_list = completed_r1_expertise.get(paper, []) + completed_r2_expertise.get(paper, [])
                conf_list = completed_r1_confidence.get(paper, []) + completed_r2_confidence.get(paper, [])
                
                if exp_list:
                    avg_exp = sum(exp for _, exp in exp_list) / len(exp_list)
                    val_exp = int(avg_exp * 10)
                    writer.writerow([paper, 'tag', '~~rev_exp', str(val_exp)])
                if conf_list:
                    avg_conf = sum(conf for _, conf in conf_list) / len(conf_list)
                    val_conf = int(avg_conf * 10)
                    writer.writerow([paper, 'tag', '~~rev_conf', str(val_conf)])
                
                if paper in r2_insufficient_set:
                    writer.writerow([paper, 'tag', 'r2-insufficient', ''])
                elif paper in reviews_sufficient_set:
                    writer.writerow([paper, 'tag', 'reviews-sufficient', ''])
                elif paper in needs_additional_reviews_set:
                    writer.writerow([paper, 'tag', 'needs-additional-reviews', ''])
                
        print(f"\nSuccessfully wrote HotCRP tags to {output_path}")
    except Exception as e:
        print(f"Error writing to {output_path}: {e}")

def load_zip_reviews(zip_path):
    """
    Parses reviews zip file and returns a dict mapping paper ID to a set of reviewer emails.
    Also returns a dictionary mapping paper ID to a list of tuples (reviewer_email, review_id)
    to check the review IDs and print them.
    """
    zip_reviews = defaultdict(set)
    zip_review_details = defaultdict(list) # paper -> list of (email, review_id)
    
    if not os.path.exists(zip_path):
        print(f"Error: Reviews zip file not found at {zip_path}")
        return zip_reviews, zip_review_details

    with zipfile.ZipFile(zip_path, 'r') as z:
        for name in z.namelist():
            m = re.search(r"review(\d+)\.txt", name)
            if not m:
                continue
            paper = m.group(1)
            try:
                content = z.read(name).decode("utf-8")
            except Exception as e:
                print(f"Error reading file {name} from zip: {e}")
                continue
            
            # Find each block starting with Begin Review and followed by Reviewer (review forms zip format)
            blocks = list(re.finditer(
                r"==\+== Begin Review #([^\n]+)\n(?:==\+== Version \d+\n)?==\+== Reviewer: [^<]*<([^>]+)>",
                content
            ))
            if blocks:
                for match in blocks:
                    review_id = match.group(1).strip()
                    email = match.group(2).strip().lower()
                    zip_reviews[paper].add(email)
                    zip_review_details[paper].append((email, review_id))
            else:
                # Fallback to text reviews zip format: Review #3A [R1]\n====...\n* Reviewer: Name <email>
                blocks = re.finditer(
                    r"^Review #(\d+[A-Z]+)(?:\s+\[([^\]]+)\])?\r?\n=+\r?\n\*\s*Reviewer:\s*[^<\r\n]*<([^>\r\n]+)>",
                    content,
                    re.MULTILINE
                )
                for match in blocks:
                    review_id = match.group(1).strip()
                    round_tag = (match.group(2) or "").strip()
                    email = match.group(3).strip().lower()
                    if round_tag in ("RR", "M", "MR", "MF"):
                        continue
                    zip_reviews[paper].add(email)
                    zip_review_details[paper].append((email, review_id))
                
    return zip_reviews, zip_review_details

def load_chairs_checked_ok(data_tags_path):
    """
    Loads papers manually checked and approved by chairs (DO NOT need additional reviews).
    """
    chairs_checked_ok = set()
    if not os.path.exists(data_tags_path):
        print(f"Warning: Data tags file not found at {data_tags_path}")
        return chairs_checked_ok
    with open(data_tags_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper_id = row.get("ID", "").strip()
            tags_str = row.get("Tags", "")
            if not paper_id:
                paper_id = row.get("paper", "").strip() or row.get("id", "").strip()
            if paper_id and "#~~chairs-checked-ok" in tags_str:
                chairs_checked_ok.add(paper_id)
    return chairs_checked_ok

def main():
    parser = argparse.ArgumentParser(description="Analyze reviewer expertise and confidence for completed R1 reviews.")
    parser.add_argument(
        "--reviews",
        default="data/from-hotcrp/asplos27-sep-reviews.csv",
        help="Path to the reviews CSV file (default: data/from-hotcrp/asplos27-sep-reviews.csv)"
    )
    parser.add_argument(
        "--assignments",
        default="data/from-hotcrp/asplos27-sep-pcassignments.csv",
        help="Path to the R1 PC assignments CSV file (default: data/from-hotcrp/asplos27-sep-pcassignments.csv)"
    )
    parser.add_argument(
        "--reviews-zip",
        default="data/from-hotcrp/asplos27-sep-reviews.zip",
        help="Path to the reviews ZIP file (default: data/from-hotcrp/asplos27-sep-reviews.zip)"
    )
    parser.add_argument(
        "--data-tags",
        default="data/from-hotcrp/asplos27-sep-data-tags.csv",
        help="Path to the papers data tags CSV file (default: data/from-hotcrp/asplos27-sep-data-tags.csv)"
    )
    parser.add_argument(
        "--new-r2-assignments",
        default="data/from-hotcrp/asplos27-sep-pcassignments.csv",
        help="Path to additional R2 assignments CSV file (default: data/from-hotcrp/asplos27-sep-pcassignments.csv)"
    )
    parser.add_argument(
        "--output",
        default="data/to-hotcrp/asplos27-sep-expertise.csv",
        help="Path to save HotCRP tags CSV file (default: data/to-hotcrp/asplos27-sep-expertise.csv)"
    )
    args = parser.parse_args()

    # Load R1 and R2 assignments
    r1_assignments, r2_assignments = load_r1_and_r2_assignments(args.assignments)
    new_r2_assignments = defaultdict(set)
    if (
        args.new_r2_assignments
        and os.path.exists(args.new_r2_assignments)
        and os.path.abspath(args.new_r2_assignments) != os.path.abspath(args.assignments)
    ):
        with open(args.new_r2_assignments, 'r', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                if row.get("action", "").strip() == "primaryreview" and row.get("round", "").strip() == "R2":
                    p = row.get("paper", "").strip()
                    e = row.get("email", "").strip().lower()
                    if p and e and p != 'all' and e != 'all':
                        new_r2_assignments[p].add(e)

    meta_assignments = load_meta_assignments(args.assignments)
    chairs_checked_ok = load_chairs_checked_ok(args.data_tags)
    
    # Load completed reviews
    (completed_r1_expertise, completed_r1_confidence, completed_r1_emails,
     completed_r2_expertise, completed_r2_confidence, completed_r2_emails) = load_all_completed_reviews(
         args.reviews, r1_assignments, r2_assignments
     )

    # Load zip reviews
    zip_reviews, zip_review_details = load_zip_reviews(args.reviews_zip)

    # Cross-check pcassignments.csv against reviews zip
    print("\n" + "="*80)
    print("Cross-checking pcassignments.csv against reviews zip...")
    print("="*80)
    missing_assignments_count = 0
    
    # Sort papers numerically
    sorted_pc_papers = sorted(r1_assignments.keys() | r2_assignments.keys(), key=lambda p: int(p) if p.isdigit() else p)
    for paper in sorted_pc_papers:
        pc_emails = r1_assignments.get(paper, set()) | r2_assignments.get(paper, set())
        zip_emails = zip_reviews.get(paper, set())
        for email in pc_emails:
            if email not in zip_emails:
                print(f"Error: PC Assignment not found in zip: Paper {paper}, Reviewer {email}")
                missing_assignments_count += 1
                
    if missing_assignments_count == 0:
        print("All PC assignments are successfully listed in the reviews zip.")
    else:
        print(f"Total missing assignments: {missing_assignments_count}")
    print("================================================================================")

    # Print out all external reviews
    external_reviews_count = 0
    print("\n" + "="*80)
    print("External Reviews Found in Zip File:")
    print("="*80)
    
    # Sort papers numerically
    sorted_zip_papers = sorted(zip_reviews.keys(), key=lambda p: int(p) if p.isdigit() else p)
    for paper in sorted_zip_papers:
        pc_emails = r1_assignments.get(paper, set()) | r2_assignments.get(paper, set())
        for email, review_id in zip_review_details[paper]:
            if email not in pc_emails:
                print(f"  Paper {paper:<4} : email = {email:<40} (Review ID: {review_id})")
                external_reviews_count += 1
                
    print(f"Total External Reviews: {external_reviews_count}")
    print("================================================================================")

    # 1. Identify papers with all R1/RR reviews completed
    completed_papers = []
    for paper, assigned_emails in r1_assignments.items():
        if assigned_emails:
            done_emails = completed_r1_emails.get(paper, set())
            if assigned_emails.issubset(done_emails):
                completed_papers.append(paper)
    
    # 2. Identify all papers (union of assigned papers, papers with completed reviews, and papers with zip reviews)
    all_papers = (
        set(r1_assignments.keys())
        | set(r2_assignments.keys())
        | set(completed_r1_expertise.keys())
        | set(completed_r1_confidence.keys())
        | set(completed_r2_expertise.keys())
        | set(completed_r2_confidence.keys())
        | set(zip_reviews.keys())
    )
    # Filter out empty string/invalid keys
    all_papers = {p for p in all_papers if p}

    combined_expertise = {
        p: completed_r1_expertise.get(p, []) + completed_r2_expertise.get(p, [])
        for p in all_papers
    }
    combined_confidence = {
        p: completed_r1_confidence.get(p, []) + completed_r2_confidence.get(p, [])
        for p in all_papers
    }

    print("\n" + "================================================================================")
    print(f"Expertise & Confidence Analysis for Completed Reviews (R1 + R2)")
    print(f"Assignments File: {args.assignments}")
    print(f"Reviews File:     {args.reviews}")
    print("================================================================================")
    
    analyze_subset(completed_papers, combined_expertise, combined_confidence, "Papers with ALL R1 reviews completed")
    print("\n" + "="*80)
    analyze_subset(all_papers, combined_expertise, combined_confidence, "All papers")
    print("================================================================================")

    # Classify papers into r2-insufficient, reviews-sufficient, and needs-additional-reviews
    r2_insufficient_set = set()
    reviews_sufficient_set = set()
    needs_additional_reviews_set = set()
    sufficient_with_pending_r2 = []
    needs_with_pending_r2 = 0
    needs_without_pending_r2 = 0

    sorted_all_papers = sorted(all_papers, key=lambda p: int(p) if p.isdigit() else p)
    for paper in sorted_all_papers:
        exp_list = combined_expertise.get(paper, [])
        total_high_exp = sum(1 for _, exp in exp_list if exp is not None and exp >= 3)

        conf_list = combined_confidence.get(paper, [])
        total_ok_conf = sum(1 for _, conf in conf_list if conf is not None and conf >= 2)

        done_r1 = completed_r1_emails.get(paper, set())
        done_r2 = completed_r2_emails.get(paper, set())
        num_completed = len(done_r1 | done_r2)

        r2_assigned_emails = r2_assignments.get(paper, set()) | new_r2_assignments.get(paper, set())
        pending_r2 = len(r2_assigned_emails - (done_r1 | done_r2))
        completed_r2 = len(done_r2)

        rem_needed = max(0, 3 - num_completed, 2 - total_high_exp, 2 - total_ok_conf)

        if paper in chairs_checked_ok or rem_needed == 0:
            # Sufficient regardless of round: >=3 completed reviews, >=2 exp>=3, >=2 conf>=2 (or chair override)
            reviews_sufficient_set.add(paper)
            if pending_r2 > 0:
                sufficient_with_pending_r2.append(paper)
        elif completed_r2 > 0 and rem_needed > pending_r2:
            # Completed R2 review(s) that are still insufficient even after pending R2 reviews
            r2_insufficient_set.add(paper)
        else:
            needs_additional_reviews_set.add(paper)
            if pending_r2 > 0:
                needs_with_pending_r2 += 1
            else:
                needs_without_pending_r2 += 1

    sort_key = lambda p: int(p) if p.isdigit() else p
    print("\n" + "="*80)
    print("Paper Tag Classification Summary:")
    print("="*80)
    print(f"  r2-insufficient:          {len(r2_insufficient_set):4d} papers -> {sorted(r2_insufficient_set, key=sort_key)}")
    print(f"  reviews-sufficient:       {len(reviews_sufficient_set):4d} papers ({len(sufficient_with_pending_r2)} with pending R2: {sorted(sufficient_with_pending_r2, key=sort_key)})")
    print(f"  needs-additional-reviews: {len(needs_additional_reviews_set):4d} papers ({needs_with_pending_r2} with pending R2, {needs_without_pending_r2} without pending R2)")
    print(f"  Total classified:         {len(r2_insufficient_set) + len(reviews_sufficient_set) + len(needs_additional_reviews_set):4d} papers")
    print("================================================================================")

    # Save tags to CSV
    save_hotcrp_tags(args.output, all_papers, completed_r1_expertise, completed_r1_confidence,
                     completed_r2_expertise, completed_r2_confidence,
                     r2_insufficient_set, reviews_sufficient_set, needs_additional_reviews_set)

if __name__ == "__main__":
    main()
