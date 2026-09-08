import csv
import os
import re
import argparse
from datetime import datetime, timedelta, timezone

def parse_datetime(dt_str):
    # Format in log: '2026-07-14 13:34:20 -1200'
    try:
        return datetime.strptime(dt_str.strip(), '%Y-%m-%d %H:%M:%S %z')
    except ValueError:
        # Fallback if timezone format differs
        return datetime.fromisoformat(dt_str.strip())

def main():
    parser = argparse.ArgumentParser(description="Analyze reviewer activity from HotCRP log.")
    parser.add_argument("--pcinfo", default="assignments/data/from-hotcrp/asplos27-apr-pcinfo.csv", help="Path to pcinfo CSV")
    parser.add_argument("--log", default="reviews/data/from-hotcrp/asplos27-apr-log.csv", help="Path to log CSV")
    parser.add_argument("--reviews", default="reviews/data/from-hotcrp/asplos27-apr-reviews.csv", help="Path to reviews CSV")
    parser.add_argument("--assignments", default="reviews/data/from-hotcrp/asplos27-apr-pcassignments.csv", help="Path to assignments CSV")
    parser.add_argument("--current-time", default="2026-07-15T12:39:33+10:00", help="Reference current time (ISO format)")
    parser.add_argument("--author-response-end", default="2026-07-09 23:59:59 -1200", help="End of author response period")
    parser.add_argument("--output", default="reviews/data/analysis/reviewer_activity.csv", help="Path to save output CSV")
    args = parser.parse_args()

    ref_time = datetime.fromisoformat(args.current_time)
    try:
        ar_end = parse_datetime(args.author_response_end)
    except Exception:
        ar_end = datetime.fromisoformat(args.author_response_end)

    # Time thresholds
    t_48h = ref_time - timedelta(hours=48)
    t_1w = ref_time - timedelta(weeks=1)
    t_2w = ref_time - timedelta(weeks=2)
    t_4w = ref_time - timedelta(weeks=4)

    # 1. Load PC info
    # email -> { 'name': name, 'group': group }
    reviewers = {}
    chairs = set()
    
    if os.path.exists(args.pcinfo):
        with open(args.pcinfo, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row['email'].strip().lower()
                given = row.get('given_name', '').strip()
                family = row.get('family_name', '').strip()
                name = f"{given} {family}".strip()
                tags = row.get('tags', '')
                roles_str = row.get('roles', '')
                role_list = [r.strip().lower() for r in roles_str.split()]
                
                # Check for chairs/admins
                if 'chair' in role_list or 'sysadmin' in role_list:
                    chairs.add(email)
                    continue
                
                # Classify
                if 'vc' in tags:
                    grp = 'VC'
                elif 'pc-full' in tags:
                    grp = 'PC'
                elif 'erc' in tags:
                    grp = 'ERC'
                elif 'pc' in role_list:
                    grp = 'PC'
                else:
                    continue
                
                reviewers[email] = {
                    'name': name,
                    'email': email,
                    'group': grp,
                    'most_recent_activity': None,
                    'most_recent_comment_or_edit': None,
                    'comments_48h': 0, 'comments_1w': 0, 'comments_2w': 0, 'comments_4w': 0, 'comments_all': 0,
                    'edits_48h': 0, 'edits_1w': 0, 'edits_2w': 0, 'edits_4w': 0, 'edits_all': 0
                }
    else:
        print(f"Error: pcinfo file not found at {args.pcinfo}")
        return

    # 2. Load reviewers from reviews to capture external reviewers
    external_emails = set()
    if os.path.exists(args.reviews):
        with open(args.reviews, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row.get('email', '').strip().lower()
                name = row.get('reviewername', '').strip()
                if email and email not in reviewers and email not in chairs:
                    external_emails.add(email)
                    reviewers[email] = {
                        'name': name,
                        'email': email,
                        'group': 'External',
                        'most_recent_activity': None,
                        'most_recent_comment_or_edit': None,
                        'comments_48h': 0, 'comments_1w': 0, 'comments_2w': 0, 'comments_4w': 0, 'comments_all': 0,
                        'edits_48h': 0, 'edits_1w': 0, 'edits_2w': 0, 'edits_4w': 0, 'edits_all': 0
                    }
    
    # 3. Load from assignments to capture external reviewers who might not have submitted a review yet
    if os.path.exists(args.assignments):
        with open(args.assignments, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row.get('email', '').strip().lower()
                if email and not email.startswith('#') and email != 'all' and email not in chairs:
                    if email not in reviewers:
                        external_emails.add(email)
                        # We don't have a name in assignments, use email prefix
                        name = email.split('@')[0]
                        reviewers[email] = {
                            'name': name,
                            'email': email,
                            'group': 'External',
                            'most_recent_activity': None,
                            'most_recent_comment_or_edit': None,
                            'comments_48h': 0, 'comments_1w': 0, 'comments_2w': 0, 'comments_4w': 0, 'comments_all': 0,
                            'edits_48h': 0, 'edits_1w': 0, 'edits_2w': 0, 'edits_4w': 0, 'edits_all': 0
                        }

    # 4. Read log and aggregate stats
    if os.path.exists(args.log):
        with open(args.log, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row.get('email', '').strip().lower()
                if email in reviewers:
                    date_str = row.get('date', '')
                    if not date_str:
                        continue
                    try:
                        log_date = parse_datetime(date_str)
                    except Exception as e:
                        print(f"Error parsing date {date_str}: {e}")
                        continue
                    
                    rev = reviewers[email]
                    
                    # Update most recent activity
                    if rev['most_recent_activity'] is None or log_date > rev['most_recent_activity']:
                        rev['most_recent_activity'] = log_date
                    
                    action = row.get('action', '')
                    
                    # Check comments created
                    is_comment = action.startswith('Comment ') and 'submitted' in action
                    # Check review edits
                    is_edit = action.startswith('Review ') and ('edited' in action or 'submitted' in action or 'updated' in action)
                    
                    if is_comment or is_edit:
                        if rev['most_recent_comment_or_edit'] is None or log_date > rev['most_recent_comment_or_edit']:
                            rev['most_recent_comment_or_edit'] = log_date
                    
                    if is_comment:
                        rev['comments_all'] += 1
                        if log_date >= t_48h:
                            rev['comments_48h'] += 1
                        if log_date >= t_1w:
                            rev['comments_1w'] += 1
                        if log_date >= t_2w:
                            rev['comments_2w'] += 1
                        if log_date >= t_4w:
                            rev['comments_4w'] += 1
                            
                    elif is_edit:
                        rev['edits_all'] += 1
                        if log_date >= t_48h:
                            rev['edits_48h'] += 1
                        if log_date >= t_1w:
                            rev['edits_1w'] += 1
                        if log_date >= t_2w:
                            rev['edits_2w'] += 1
                        if log_date >= t_4w:
                            rev['edits_4w'] += 1
    else:
        print(f"Error: Log file not found at {args.log}")
        return

    # 5. Group and sort
    groups = {
        'VC': [],
        'PC': [],
        'ERC': [],
        'External': []
    }
    
    for rev in reviewers.values():
        groups[rev['group']].append(rev)

    # Sort each group: longest time since most recent comment or edit at the top.
    # If None (Never), it's the oldest (longest time).
    def sort_key(r):
        dt = r['most_recent_comment_or_edit']
        if dt is None:
            # Return a timezone-aware datetime.min
            return datetime.min.replace(tzinfo=timezone.utc)
        return dt

    for g_name in groups:
        groups[g_name].sort(key=sort_key)

    # 6. Write output CSV and print results
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    
    csv_headers = [
        'group', 'name', 'email', 'most_recent_comment_or_edit_days', 'most_recent_activity_days',
        'comments_48h', 'edits_48h',
        'comments_1w', 'edits_1w',
        'comments_2w', 'edits_2w',
        'comments_4w', 'edits_4w',
        'comments_all', 'edits_all'
    ]
    
    with open(args.output, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=csv_headers)
        writer.writeheader()
        
        order = ['VC', 'PC', 'ERC', 'External']
        for g_name in order:
            for rev in groups[g_name]:
                act_dt = rev['most_recent_activity']
                act_days = f"{max(0.0, (ref_time - act_dt).total_seconds() / 86400.0):.1f}" if act_dt else 'Never'
                
                cmt_dt = rev['most_recent_comment_or_edit']
                cmt_days = f"{max(0.0, (ref_time - cmt_dt).total_seconds() / 86400.0):.1f}" if cmt_dt else 'Never'
                
                row_data = {
                    'group': rev['group'],
                    'name': rev['name'],
                    'email': rev['email'],
                    'most_recent_comment_or_edit_days': cmt_days,
                    'most_recent_activity_days': act_days,
                    'comments_48h': rev['comments_48h'],
                    'edits_48h': rev['edits_48h'],
                    'comments_1w': rev['comments_1w'],
                    'edits_1w': rev['edits_1w'],
                    'comments_2w': rev['comments_2w'],
                    'edits_2w': rev['edits_2w'],
                    'comments_4w': rev['comments_4w'],
                    'edits_4w': rev['edits_4w'],
                    'comments_all': rev['comments_all'],
                    'edits_all': rev['edits_all']
                }
                writer.writerow(row_data)

    # Also print to stdout in a nice format
    print(f"Analysis saved to {args.output}\n")
    print(f"{'Group':<10} | {'Name':<35} | {'Email':<40} | {'Comment/Edit (days)':<20} | {'Activity (days)':<15} | {'Comments (48h/1w/2w/4w/all)':<28} | {'Review Edits (48h/1w/2w/4w/all)'}")
    print("-" * 190)
    for g_name in order:
        for rev in groups[g_name]:
            act_dt = rev['most_recent_activity']
            act_days = f"{max(0.0, (ref_time - act_dt).total_seconds() / 86400.0):.1f}" if act_dt else 'Never'
            
            cmt_dt = rev['most_recent_comment_or_edit']
            cmt_days = f"{max(0.0, (ref_time - cmt_dt).total_seconds() / 86400.0):.1f}" if cmt_dt else 'Never'
            
            comm_str = f"{rev['comments_48h']}/{rev['comments_1w']}/{rev['comments_2w']}/{rev['comments_4w']}/{rev['comments_all']}"
            edit_str = f"{rev['edits_48h']}/{rev['edits_1w']}/{rev['edits_2w']}/{rev['edits_4w']}/{rev['edits_all']}"
            print(f"{rev['group']:<10} | {rev['name']:<35} | {rev['email']:<40} | {cmt_days:<20} | {act_days:<15} | {comm_str:<28} | {edit_str}")

    # 7. Print papers with no comments since end of author response period
    print("\n" + "=" * 120)
    print(f"Papers with no comments since the end of the author response period ({args.author_response_end})")
    print("=" * 120)
    
    # Build global email to name mapping
    email_to_name = {}
    if os.path.exists(args.pcinfo):
        with open(args.pcinfo, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row['email'].strip().lower()
                given = row.get('given_name', '').strip()
                family = row.get('family_name', '').strip()
                name = f"{given} {family}".strip()
                if email and name:
                    email_to_name[email] = name
                    
    if os.path.exists(args.reviews):
        with open(args.reviews, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row.get('email', '').strip().lower()
                name = row.get('reviewername', '').strip()
                if email and name and email not in email_to_name:
                    email_to_name[email] = name

    # Load papers, titles, and assignments
    papers_data = {} # paper_id -> {'title': title, 'vc_email': '', 'reviewer_emails': set()}
    
    if os.path.exists(args.assignments):
        with open(args.assignments, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                pid = row['paper'].strip()
                if not pid:
                    continue
                if pid not in papers_data:
                    papers_data[pid] = {'title': '', 'vc_email': '', 'reviewer_emails': set()}
                
                title = row.get('title')
                if title:
                    papers_data[pid]['title'] = title
                
                action = row.get('action')
                email = row.get('email', '').strip().lower()
                if email and not email.startswith('#') and email != 'all':
                    if action == 'metareview':
                        papers_data[pid]['vc_email'] = email
                    elif action in ('primaryreview', 'secondaryreview'):
                        papers_data[pid]['reviewer_emails'].add(email)

    # Fallback VC assignments
    vc_assignments_file = "assignments/data/to-hotcrp/asplos27-apr-vc-assignments.csv"
    if os.path.exists(vc_assignments_file):
        with open(vc_assignments_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                pid = row['paper'].strip()
                email = row.get('email', '').strip().lower()
                if pid and pid in papers_data and not papers_data[pid]['vc_email'] and email:
                    papers_data[pid]['vc_email'] = email

    # Track most recent comment per paper from log
    paper_last_comment = {}
    if os.path.exists(args.log):
        with open(args.log, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                action = row.get('action', '')
                if action.startswith('Comment ') and not action.endswith('deleted'):
                    pid = row.get('paper', '').strip()
                    if pid and pid in papers_data:
                        date_str = row.get('date', '')
                        if date_str:
                            try:
                                log_date = parse_datetime(date_str)
                                if pid not in paper_last_comment or log_date > paper_last_comment[pid]:
                                    paper_last_comment[pid] = log_date
                            except Exception:
                                pass

    # Filter papers with no comments since ar_end
    silent_papers = []
    for pid, p_info in papers_data.items():
        last_cmt = paper_last_comment.get(pid)
        if last_cmt is None or last_cmt <= ar_end:
            silent_papers.append((pid, p_info))
            
    # Sort papers first by VC name, and then by paper number
    def get_sort_key(item):
        pid, p_info = item
        vc_email = p_info['vc_email']
        vc_name = email_to_name.get(vc_email, vc_email)
        return (vc_name.lower(), int(pid))
        
    silent_papers.sort(key=get_sort_key)
    
    # Print results
    print(f"{'Paper':<6} | {'Title (first 30 chars)':<30} | {'VC Name':<25} | {'Reviewer Names'}")
    print("-" * 120)
    for pid, p_info in silent_papers:
        title_truncated = p_info['title'][:30]
        if len(p_info['title']) > 30:
            title_truncated = title_truncated[:27] + "..."
            
        vc_email = p_info['vc_email']
        vc_name = email_to_name.get(vc_email, vc_email)
        
        rev_names = []
        for r_email in sorted(list(p_info['reviewer_emails'])):
            r_name = email_to_name.get(r_email, r_email)
            rev_names.append(r_name)
        revs_str = ", ".join(rev_names)
        
        print(f"{pid:<6} | {title_truncated:<30} | {vc_name:<25} | {revs_str}")
    
    print("-" * 120)
    print(f"Total papers: {len(silent_papers)}")

if __name__ == '__main__':
    main()
