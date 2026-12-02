import csv
import os
import argparse
from collections import defaultdict

def main():
    parser = argparse.ArgumentParser(description="Analyze straggler reviews for ASPLOS '27 Round 1 (R1).")
    parser.add_argument(
        "--reviews",
        default="data/from-hotcrp/asplos27-sep-reviews.csv",
        help="Path to the reviews CSV file (default: data/from-hotcrp/asplos27-sep-reviews.csv)"
    )
    parser.add_argument(
        "--assignments",
        default="../assignments/data/to-hotcrp/asplos27-sep-r1-pc-assignments-all.csv",
        help="Path(s) to R1 PC assignments CSV file(s), comma-separated (default: ../assignments/data/to-hotcrp/asplos27-sep-r1-pc-assignments-all.csv, or batch A + B files)"
    )
    parser.add_argument(
        "--rejected-papers",
        default="84",
        help="Comma-separated list of papers rejected after initial R1 batch (default: '84')"
    )
    parser.add_argument(
        "--pcinfo",
        default="../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv",
        help="Path to the PC info CSV file (default: ../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv)"
    )
    parser.add_argument(
        "--output",
        default="data/analysis/stragglers.csv",
        help="Path to save the output analysis CSV file (default: data/analysis/stragglers.csv)"
    )
    parser.add_argument(
        "--zero",
        action="store_true",
        help="On the console, print only reviewers with zero completed reviews, sorted by Firstname, Lastname"
    )
    args = parser.parse_args()

    # 1. Load PC/ERC info to get names and roles
    reviewer_names = {}
    reviewer_first_last = {}
    reviewer_roles = {}
    if os.path.exists(args.pcinfo):
        with open(args.pcinfo, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row['email'].strip()
                given = row.get('given_name', '').strip()
                family = row.get('family_name', '').strip()
                reviewer_names[email] = f"{given} {family}".strip()
                reviewer_first_last[email] = (given, family)
                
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
    rejected_papers = {p.strip() for p in args.rejected_papers.split(',') if p.strip()}
    assignment_files = [p.strip() for p in args.assignments.split(',') if p.strip()]
    if len(assignment_files) == 1 and not os.path.exists(assignment_files[0]):
        batch_a = "../assignments/data/to-hotcrp/asplos27-sep-r1-pc-assignments.csv"
        batch_b = "../assignments/data/to-hotcrp/asplos27-sep-r1-pc-assignments-b.csv"
        fallback_files = [f for f in (batch_a, batch_b) if os.path.exists(f)]
        if fallback_files:
            assignment_files = fallback_files

    assigned_by_reviewer = defaultdict(set)
    found_any = False
    for assign_file in assignment_files:
        if os.path.exists(assign_file):
            found_any = True
            with open(assign_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # We count only primary reviews in R1
                    if row.get('action') in ('primary', 'primaryreview') and row.get('email') != 'all':
                        paper = row['paper'].strip()
                        if paper in rejected_papers:
                            continue
                        email = row['email'].strip()
                        assigned_by_reviewer[email].add(paper)
        else:
            print(f"Warning: Assignments file not found at {assign_file}")

    if not found_any:
        print(f"Error: No assignments files found ({args.assignments})")
        return

    # 3. Load completed reviews matching R1 assignments
    completed_by_reviewer = defaultdict(set)
    if os.path.exists(args.reviews):
        with open(args.reviews, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper = row['paper'].strip()
                email = row['email'].strip()
                
                if email in assigned_by_reviewer:
                    overall_merit = (row.get('Overall Merit') or '').strip()
                    overall_strong = (row.get('Overall strong ASPLOS paper') or row.get('Overall Strong ASPLOS paper') or '').strip()
                    # Any review with Overall Merit is a completed R1 full review (even if manually reassigned in HotCRP)
                    if overall_merit and overall_merit != 'None':
                        completed_by_reviewer[email].add(paper)
                    elif paper in assigned_by_reviewer[email] and overall_strong and overall_strong != 'None':
                        completed_by_reviewer[email].add(paper)
    else:
        print(f"Warning: Reviews file not found at {args.reviews}")

    # 4. Build straggler report rows
    report = []
    for email, assigned_papers in assigned_by_reviewer.items():
        name = reviewer_names.get(email, "Unknown")
        role = reviewer_roles.get(email, "Unknown")
        completed_papers = completed_by_reviewer[email]
        completed_count = len(completed_papers)
        assigned_count = max(len(assigned_papers), completed_count)
        outstanding_count = max(0, assigned_count - completed_count)
        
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
    if args.zero:
        console_rows = [r for r in report if r['completed'] == 0]
        console_rows.sort(key=lambda x: (
            reviewer_first_last.get(x['email'], (x['name'], ''))[0].lower(),
            reviewer_first_last.get(x['email'], (x['name'], ''))[1].lower(),
            x['email'].lower()
        ))
        print(f"\nReviewers with Zero Completed Reviews ({len(console_rows)} reviewers, sorted by Firstname, Lastname):")
    else:
        console_rows = report
        print("\nStraggler Reviews Summary (sorted by outstanding descending):")

    print(f"{'Name':<30} {'Email':<35} {'Role':<6} {'Assigned':<8} {'Completed':<9} {'Outstanding':<11}")
    print("-" * 105)
    for r in console_rows:
        print(f"{r['name']:<30} {r['email']:<35} {r['role']:<6} {r['assigned']:<8} {r['completed']:<9} {r['outstanding']:<11}")

    total_assigned = sum(r['assigned'] for r in console_rows)
    total_completed = sum(r['completed'] for r in console_rows)
    total_outstanding = sum(r['outstanding'] for r in console_rows)
    print("-" * 105)
    print(f"{'TOTAL':<30} {'':<35} {'':<6} {total_assigned:<8} {total_completed:<9} {total_outstanding:<11}")

if __name__ == '__main__':
    main()
