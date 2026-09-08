import csv
import os
import argparse
from collections import defaultdict

def main():
    parser = argparse.ArgumentParser(description="Analyze straggler reviews for ASPLOS '27 Round 1 (R1).")
    parser.add_argument(
        "--reviews",
        default="data/from-hotcrp/asplos27-apr-reviews-20260609-18.csv",
        help="Path to the reviews CSV file (default: data/from-hotcrp/asplos27-apr-reviews-20260609-18.csv)"
    )
    parser.add_argument(
        "--assignments",
        default="../assignments/data/to-hotcrp/asplos27-apr-r1-pc-assignments-all.csv",
        help="Path to the R1 PC assignments CSV file (default: ../assignments/data/to-hotcrp/asplos27-apr-r1-pc-assignments-all.csv)"
    )
    parser.add_argument(
        "--pcinfo",
        default="../assignments/data/from-hotcrp/asplos27-apr-pcinfo.csv",
        help="Path to the PC info CSV file (default: ../assignments/data/from-hotcrp/asplos27-apr-pcinfo.csv)"
    )
    parser.add_argument(
        "--output",
        default="data/analysis/stragglers.csv",
        help="Path to save the output analysis CSV file (default: data/analysis/stragglers.csv)"
    )
    args = parser.parse_args()

    # 1. Load PC/ERC info to get names and roles
    reviewer_names = {}
    reviewer_roles = {}
    if os.path.exists(args.pcinfo):
        with open(args.pcinfo, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row['email'].strip()
                given = row.get('given_name', '').strip()
                family = row.get('family_name', '').strip()
                reviewer_names[email] = f"{given} {family}".strip()
                
                tags = row.get('tags', '')
                if 'pc-full' in tags:
                    reviewer_roles[email] = 'PC'
                elif 'erc' in tags:
                    reviewer_roles[email] = 'ERC'
                else:
                    reviewer_roles[email] = 'Other'
    else:
        print(f"Warning: PC info file not found at {args.pcinfo}")

    # 2. Load R1 assignments
    assigned_by_reviewer = defaultdict(set)
    if os.path.exists(args.assignments):
        with open(args.assignments, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                # We count only primary reviews in R1
                if row.get('action') == 'primary' and row.get('email') != 'all':
                    paper = row['paper'].strip()
                    email = row['email'].strip()
                    assigned_by_reviewer[email].add(paper)
    else:
        print(f"Error: Assignments file not found at {args.assignments}")
        return

    # 3. Load completed reviews matching R1 assignments
    completed_by_reviewer = defaultdict(set)
    if os.path.exists(args.reviews):
        with open(args.reviews, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row['paper'].strip()
                email = row['email'].strip()
                
                # Check if the review is matching R1 assignments
                if email in assigned_by_reviewer and paper in assigned_by_reviewer[email]:
                    # A review is submitted/completed if overall merit or overall strong asplos paper is populated
                    overall_merit = row.get('Overall Merit', '').strip()
                    overall_strong = row.get('Overall Strong ASPLOS paper', '').strip()
                    if overall_merit or overall_strong:
                        completed_by_reviewer[email].add(paper)
    else:
        print(f"Warning: Reviews file not found at {args.reviews}")

    # 4. Build straggler report rows
    report = []
    for email, assigned_papers in assigned_by_reviewer.items():
        name = reviewer_names.get(email, "Unknown")
        role = reviewer_roles.get(email, "Unknown")
        assigned_count = len(assigned_papers)
        completed_papers = completed_by_reviewer[email]
        completed_count = len(completed_papers)
        outstanding_count = assigned_count - completed_count
        
        report.append({
            'email': email,
            'name': name,
            'role': role,
            'assigned': assigned_count,
            'completed': completed_count,
            'outstanding': outstanding_count
        })

    # Sort report: outstanding desc, then assigned desc, then name
    report.sort(key=lambda x: (-x['outstanding'], -x['assigned'], x['name']))

    # 5. Write output to CSV file
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['email', 'name', 'role', 'assigned', 'completed', 'outstanding'])
        writer.writeheader()
        for r in report:
            writer.writerow(r)
    print(f"Successfully wrote stragglers to {args.output}")

    # 6. Print summary to console
    print("\nStraggler Reviews Summary (sorted by outstanding descending):")
    print(f"{'Name':<30} {'Email':<35} {'Role':<6} {'Assigned':<8} {'Completed':<9} {'Outstanding':<11}")
    print("-" * 105)
    for r in report:
        # Show all reviewers with outstanding reviews, or at least show first 30
        print(f"{r['name']:<30} {r['email']:<35} {r['role']:<6} {r['assigned']:<8} {r['completed']:<9} {r['outstanding']:<11}")

    total_assigned = sum(r['assigned'] for r in report)
    total_completed = sum(r['completed'] for r in report)
    total_outstanding = sum(r['outstanding'] for r in report)
    print("-" * 105)
    print(f"{'TOTAL':<30} {'':<35} {'':<6} {total_assigned:<8} {total_completed:<9} {total_outstanding:<11}")

if __name__ == '__main__':
    main()
