import csv
from collections import defaultdict
import os
import datetime
import argparse
import glob

def main():
    parser = argparse.ArgumentParser(description='Analyze rapid round papers and compute percentiles.')
    parser.add_argument('--base-percentiles', type=str, help='Path to base percentiles CSV file.')
    parser.add_argument('--normalize-pctl', action='store_true', help='Normalize percentiles to remove drift.')
    parser.add_argument('--threshold', type=float, default=0.3, help='Advancement threshold proportion (default: 0.3, i.e., 30%% advancement with +/- 10%% adjudication bucket).')
    parser.add_argument('--exclude', action='append', help='Exclude/discard all reviews by the nominated user (email or username). Can be specified multiple times.')
    args = parser.parse_args()

    threshold = args.threshold
    if threshold > 1.0:
        threshold = threshold / 100.0

    lower_cutoff = max(0, min(100, int(round((1.0 - (threshold + 0.1)) * 100))))
    upper_cutoff = max(0, min(100, int(round((1.0 - (threshold - 0.1)) * 100))))
    print(f"Advancement threshold: {threshold:.2f} (Boundaries: reject <= {lower_cutoff}, adjudicate {lower_cutoff+1}-{upper_cutoff}, advance >= {upper_cutoff+1})")

    excluded_users = set()
    if args.exclude:
        for item in args.exclude:
            for u in item.split(','):
                u_clean = u.strip().lower()
                if u_clean:
                    excluded_users.add(u_clean)
        for user in sorted(excluded_users):
            print(f"Reviewer will be ignored: {user}")

    def is_reviewer_excluded(email, reviewername):
        if not excluded_users:
            return False
        email_clean = (email or '').strip().lower()
        if email_clean in excluded_users:
            return True
        username = email_clean.split('@')[0] if '@' in email_clean else ''
        if username and username in excluded_users:
            return True
        name_clean = (reviewername or '').strip().lower()
        if name_clean in excluded_users:
            return True
        return False

    combined_file = "../assignments/data/paper-reviewer-combined-scores.csv"
    reviews_file = "data/from-hotcrp/asplos27-sep-reviews.csv"
    output_file = "data/analysis/paper-stats.csv"

    # Load Combined scores
    combined_scores = {} # (paper_id, email) -> score
    if os.path.exists(combined_file):
        with open(combined_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                paper_id = row['paper']
                email = row['reviewer']
                score = float(row['score'])
                combined_scores[(paper_id, email)] = score
    else:
        print(f"Warning: Combined scores file not found at {combined_file}")

    # Load PC info to identify Vice Chairs
    pcinfo_file = "../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv"
    vc_emails = set()
    if os.path.exists(pcinfo_file):
        with open(pcinfo_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                email = row['email']
                tags = row.get('tags', '')
                if 'vc' in tags:
                    vc_emails.add(email)
    else:
        print(f"Warning: PC info file not found at {pcinfo_file}")

    # Load R1 assigned papers to preserve sc_advance tag
    papers_with_r1_assignments = set()
    r1_files_pattern = "../assignments/data/to-hotcrp/asplos27-sep-rr-to-r1-*.csv"
    for r1_file in glob.glob(r1_files_pattern):
        print(f"Loading R1 assignments from {r1_file}")
        with open(r1_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                papers_with_r1_assignments.add(row['paper'])



    # Accumulate stats by paper
    paper_stats = defaultdict(lambda: {
        'reviews_count': 0,
        'non_vc_reviews_count': 0,
        'raw_reviews_count': 0,
        'raw_non_vc_reviews_count': 0,
        'discarded_reviews_count': 0,
        'combined_scores': [],
        'expertise_scores': [],
        'confidence_scores': [],
        'overall_data': [], # Store tuples (score, weight)
        'architecture_data': [],
        'pl_data': [],
        'os_data': [],
        'new_area_data': [],
        'asplos_data': [] # Store tuples (reviewer_avg, weight)
    })

    excluded_reviews_count = 0
    affected_papers = set()
    with open(reviews_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper = row['paper']
            if paper in papers_with_r1_assignments:
                continue
            email = row.get('email', '')
            reviewername = row.get('reviewername') or row.get('reviewer', '')

            stats = paper_stats[paper]
            stats['raw_reviews_count'] += 1
            if email and email not in vc_emails:
                stats['raw_non_vc_reviews_count'] += 1

            if is_reviewer_excluded(email, reviewername):
                excluded_reviews_count += 1
                affected_papers.add(paper)
                stats['discarded_reviews_count'] += 1
                continue

            stats['reviews_count'] += 1
            if email and email not in vc_emails:
                stats['non_vc_reviews_count'] += 1
            
            # Combined Score (Weight)
            r_score = combined_scores.get((paper, email))
            if r_score is not None:
                stats['combined_scores'].append(r_score)
            
            # Expertise
            expertise = row.get('Reviewer expertise')
            if expertise:
                try:
                    stats['expertise_scores'].append(int(expertise))
                except ValueError:
                    pass
                
            # Confidence
            confidence = row.get('Confidence')
            if confidence:
                try:
                    stats['confidence_scores'].append(int(confidence))
                except ValueError:
                    pass
                
            # Overall
            overall = row.get('Overall strong ASPLOS paper') or row.get('Overall Strong ASPLOS paper')
            if overall:
                try:
                    val = int(overall)
                    stats['overall_data'].append((val, r_score))
                except ValueError:
                    pass
                
            # Advancement scores for ASPLOS calculation
            adv_scores = []
            
            # Advances computer architecture research
            arch = row.get('Advances computer architecture research')
            if arch:
                try:
                    val = int(arch)
                    stats['architecture_data'].append((val, r_score))
                    adv_scores.append(val)
                except ValueError:
                    pass
                
            # Advances programming languages research
            pl = row.get('Advances programming languages research')
            if pl:
                try:
                    val = int(pl)
                    stats['pl_data'].append((val, r_score))
                    adv_scores.append(val)
                except ValueError:
                    pass
                
            # Advances operating systems research
            os_score = row.get('Advances operating systems research')
            if os_score:
                try:
                    val = int(os_score)
                    stats['os_data'].append((val, r_score))
                    adv_scores.append(val)
                except ValueError:
                    pass
                
            # Introduces new area
            new_area = row.get('Introduces new area')
            if new_area:
                try:
                    val = int(new_area)
                    stats['new_area_data'].append((val, r_score))
                    adv_scores.append(val)
                except ValueError:
                    pass
                    
            # Calculate reviewer ASPLOS score (average of best two)
            if adv_scores:
                best_two = sorted(adv_scores, reverse=True)[:2]
                reviewer_asplos = sum(best_two) / len(best_two)
                stats['asplos_data'].append((reviewer_asplos, r_score))

    if excluded_users:
        sorted_affected = sorted(affected_papers, key=int)
        papers_str = ", ".join(sorted_affected)
        print(f"Discarded {excluded_reviews_count} reviews across {len(sorted_affected)} affected papers: {papers_str}")

    def compute_weighted_avg(data):
        # data is a list of tuples (score, weight)
        # filter out None weights
        valid_data = [(s, w) for s, w in data if w is not None]
        if not valid_data:
            return None
        total_weight = sum(w for s, w in valid_data)
        if total_weight == 0:
            return None
        return sum(s * w for s, w in valid_data) / total_weight

    def compute_avg(data):
        # data is a list of tuples (score, weight) or just scores
        # if tuples, extract scores
        if not data:
            return None
        if isinstance(data[0], tuple):
            scores = [s for s, w in data]
        else:
            scores = data
        return sum(scores) / len(scores) if scores else None

    # Compute averages for all papers first
    computed_stats = {}
    for paper in sorted(paper_stats.keys(), key=int):
        stats = paper_stats[paper]
        
        avg_combined = sum(stats['combined_scores']) / len(stats['combined_scores']) if stats['combined_scores'] else None
        avg_expertise = sum(stats['expertise_scores']) / len(stats['expertise_scores']) if stats['expertise_scores'] else None
        avg_confidence = sum(stats['confidence_scores']) / len(stats['confidence_scores']) if stats['confidence_scores'] else None
        
        avg_overall = compute_avg(stats['overall_data'])
        wavg_overall = compute_weighted_avg(stats['overall_data'])
        
        avg_arch = compute_avg(stats['architecture_data'])
        wavg_arch = compute_weighted_avg(stats['architecture_data'])
        
        avg_pl = compute_avg(stats['pl_data'])
        wavg_pl = compute_weighted_avg(stats['pl_data'])
        
        avg_os = compute_avg(stats['os_data'])
        wavg_os = compute_weighted_avg(stats['os_data'])
        
        avg_new_area = compute_avg(stats['new_area_data'])
        wavg_new_area = compute_weighted_avg(stats['new_area_data'])
        
        avg_asplos = compute_avg(stats['asplos_data'])
        wavg_asplos = compute_weighted_avg(stats['asplos_data'])
        
        computed_stats[paper] = {
            'reviews_count': stats['reviews_count'],
            'non_vc_reviews_count': stats['non_vc_reviews_count'],
            'raw_reviews_count': stats['raw_reviews_count'],
            'raw_non_vc_reviews_count': stats['raw_non_vc_reviews_count'],
            'discarded_reviews_count': stats['discarded_reviews_count'],
            'avg_combined': avg_combined,
            'avg_expertise': avg_expertise,
            'avg_confidence': avg_confidence,
            'avg_overall': avg_overall,
            'wavg_overall': wavg_overall,
            'avg_arch': avg_arch,
            'wavg_arch': wavg_arch,
            'avg_pl': avg_pl,
            'wavg_pl': wavg_pl,
            'avg_os': avg_os,
            'wavg_os': wavg_os,
            'avg_new_area': avg_new_area,
            'wavg_new_area': wavg_new_area,
            'avg_asplos': avg_asplos,
            'wavg_asplos': wavg_asplos
        }

    def compute_percentiles(stats_dict, key):
        values = [v[key] for v in stats_dict.values() if v[key] is not None]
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
            val_to_pct[val] = pct
            
        return val_to_pct

    rank_overall = compute_percentiles(computed_stats, 'wavg_overall')
    rank_asplos = compute_percentiles(computed_stats, 'wavg_asplos')

    # Compute pct for all papers
    for paper, stats in computed_stats.items():
        w_overall = stats['wavg_overall']
        w_asplos = stats['wavg_asplos']
        
        r_overall = rank_overall.get(w_overall) if w_overall is not None else None
        r_asplos = rank_asplos.get(w_asplos) if w_asplos is not None else None
        
        pct = None
        if r_overall is not None and r_asplos is not None:
            pct = (2/3) * r_overall + (1/3) * r_asplos
        
        stats['pct'] = pct

    # Compute rank based on pct
    unfrozen_papers = set()
    if args.base_percentiles:
        print(f"Using base percentiles from {args.base_percentiles}")
        base_percentiles = {}
        with open(args.base_percentiles, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                base_percentiles[row['paper']] = int(row['percentile'])
                # Subset of computed stats for frozen papers
        frozen_stats = {p: stats for p, stats in computed_stats.items() if p in base_percentiles and stats['pct'] is not None}
        
        if frozen_stats:
            # Compute percentiles among frozen papers
            frozen_val_to_pct = compute_percentiles(frozen_stats, 'pct')
            
            print("\nAnalyzing movement of frozen papers:")
            for paper, stats in frozen_stats.items():
                pct_val = stats['pct']
                new_rank = frozen_val_to_pct.get(pct_val)
                base_rank = base_percentiles[paper]
                
                if new_rank is not None and abs(new_rank - base_rank) > 3:
                    unfrozen_papers.add(paper)
                    print(f"  Paper {paper}: moved from {base_rank} to {new_rank} (diff {abs(new_rank - base_rank)}). Unfreezing.")
            
            # Remove unfrozen papers from base_percentiles
            for paper in unfrozen_papers:
                del base_percentiles[paper]
            
            print(f"Total papers unfrozen: {len(unfrozen_papers)}")
            
        # Compute percentiles by interpolation
        rank_by_pct = {}
        
        # Get calibration points from base file
        calibration_points = []
        for paper, rank in base_percentiles.items():
            if paper in computed_stats and computed_stats[paper]['pct'] is not None:
                calibration_points.append((computed_stats[paper]['pct'], rank))
                
        if not calibration_points:
             print("Warning: No calibration points found. Falling back to standard percentiles.")
             rank_by_pct = compute_percentiles(computed_stats, 'pct')
        else:
            calibration_points.sort(key=lambda x: x[0])
            
            # Function to interpolate
            def interpolate(score):
                if score < calibration_points[0][0]:
                    s1, p1 = calibration_points[0]
                    s2, p2 = calibration_points[1] if len(calibration_points) > 1 else (s1+1, p1)
                    p = p1 + (p2 - p1) * (score - s1) / (s2 - s1) if s1 != s2 else p1
                elif score > calibration_points[-1][0]:
                    s1, p1 = calibration_points[-2] if len(calibration_points) > 1 else (calibration_points[-1][0]-1, calibration_points[-1][1])
                    s2, p2 = calibration_points[-1]
                    p = p1 + (p2 - p1) * (score - s1) / (s2 - s1) if s1 != s2 else p2
                else:
                    for i in range(len(calibration_points) - 1):
                        s1, p1 = calibration_points[i]
                        s2, p2 = calibration_points[i+1]
                        if s1 <= score <= s2:
                            if s1 == s2:
                                p = p1
                            else:
                                p = p1 + (p2 - p1) * (score - s1) / (s2 - s1)
                            break
                return max(1, min(100, int(round(p))))

                        
            # Check for discrepancies (how well interpolation reproduces base ranks)
            discrepancies = []
            for paper, base_rank in base_percentiles.items():
                if paper in computed_stats:
                    pct_val = computed_stats[paper]['pct']
                    if pct_val is not None:
                        interpolated_rank = interpolate(pct_val)
                        if interpolated_rank != base_rank:
                            discrepancies.append((paper, base_rank, interpolated_rank))
            
            if discrepancies:
                print(f"Info: {len(discrepancies)} papers would have different percentiles by interpolation than in base file.")
                for paper, base, interp in discrepancies[:10]:
                    print(f"  Paper {paper}: base={base}, interpolated={interp}")
            else:
                print("Confirmation: Interpolation perfectly reproduces all base percentiles.")

            # Report for new papers with >= 3 non-VC reviews
            new_papers = []
            for paper, stats in computed_stats.items():
                if stats['raw_non_vc_reviews_count'] >= 3 and paper not in base_percentiles:
                    pct_val = stats['pct']
                    if pct_val is not None:
                        final_rank = interpolate(pct_val)
                        new_papers.append((paper, pct_val, final_rank))
            
            if new_papers:
                print(f"\nReport for new papers with >= 3 non-VC reviews ({len(new_papers)} papers):")
                print(f"{'Paper':<6} {'Score':<10} {'Percentile':<10}")
                new_papers.sort(key=lambda x: x[1], reverse=True) # Sort by score descending
                for paper, score, pctl in new_papers:
                    print(f"{paper:<6} {score:<10.2f} {pctl:<10d}")
                
                # Histogram for new papers
                new_ranks = [pctl for p, s, pctl in new_papers]
                new_rank_counts = defaultdict(int)
                for r in new_ranks:
                    new_rank_counts[r] += 1
                
                print("\nHistogram of percentile scoring for new papers:")
                if new_rank_counts:
                    max_r = max(new_rank_counts.keys())
                    min_r = min(new_rank_counts.keys())
                    for r in range(min_r, max_r + 1):
                        count = new_rank_counts.get(r, 0)
                        if count > 0:
                            bar = '*' * count
                            print(f"  Rank {r:2d}: {count:3d} papers {bar}")
                
                # Distribution among categories
                advance_count = sum(1 for r in new_ranks if r > upper_cutoff)
                adjudicate_count = sum(1 for r in new_ranks if lower_cutoff < r <= upper_cutoff)
                reject_count = sum(1 for r in new_ranks if r <= lower_cutoff)
                
                total_new = len(new_papers)
                print("\nDistribution among categories for new papers:")
                print(f"  sc_advance     : {advance_count:3d} papers ({advance_count/total_new*100:.1f}%)")
                print(f"  sc_adjudicate  : {adjudicate_count:3d} papers ({adjudicate_count/total_new*100:.1f}%)")
                print(f"  sc_reject      : {reject_count:3d} papers ({reject_count/total_new*100:.1f}%)")
    else:
        rank_by_pct = compute_percentiles(computed_stats, 'pct')

    # Build mapping from rank to scores
    rank_to_scores = defaultdict(list)
    for paper, stats in computed_stats.items():
        pct_val = stats['pct']
        if pct_val is not None:
            if args.base_percentiles:
                final_rank = base_percentiles.get(paper)
                if final_rank is None:
                    final_rank = interpolate(pct_val)
            else:
                final_rank = rank_by_pct.get(pct_val)
            if final_rank is not None:
                rank_to_scores[final_rank].append(pct_val)

    # Write output
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow([
            'paper', 'pct', 'rank', 'reviews_completed', 'avg_reviewer_score', 
            'avg_expertise', 'avg_confidence', 
            'avg_overall', 'wavg_overall', 'rank_overall',
            'avg_architecture', 'wavg_architecture',
            'avg_pl', 'wavg_pl',
            'avg_os', 'wavg_os',
            'avg_new_area', 'wavg_new_area',
            'avg_asplos', 'wavg_asplos', 'rank_asplos'
        ])
        
        for paper in sorted(computed_stats.keys(), key=int):
            stats = computed_stats[paper]
            
            pct = stats['pct']
            w_overall = stats['wavg_overall']
            w_asplos = stats['wavg_asplos']
            
            r_overall = rank_overall.get(w_overall) if w_overall is not None else ''
            r_asplos = rank_asplos.get(w_asplos) if w_asplos is not None else ''
            
            final_rank = ''
            if pct is not None:
                if args.base_percentiles:
                    final_rank = base_percentiles.get(paper)
                    if final_rank is None:
                        final_rank = interpolate(pct)
                else:
                    final_rank = rank_by_pct.get(pct)
            
            row_data = [
                paper,
                f"{pct:.2f}" if pct is not None else '',
                final_rank,
                stats['reviews_count'],
                f"{stats['avg_combined']:.2f}" if stats['avg_combined'] is not None else '',
                f"{stats['avg_expertise']:.2f}" if stats['avg_expertise'] is not None else '',
                f"{stats['avg_confidence']:.2f}" if stats['avg_confidence'] is not None else '',
                f"{stats['avg_overall']:.2f}" if stats['avg_overall'] is not None else '',
                f"{stats['wavg_overall']:.2f}" if stats['wavg_overall'] is not None else '',
                r_overall,
                f"{stats['avg_arch']:.2f}" if stats['avg_arch'] is not None else '',
                f"{stats['wavg_arch']:.2f}" if stats['wavg_arch'] is not None else '',
                f"{stats['avg_pl']:.2f}" if stats['avg_pl'] is not None else '',
                f"{stats['wavg_pl']:.2f}" if stats['wavg_pl'] is not None else '',
                f"{stats['avg_os']:.2f}" if stats['avg_os'] is not None else '',
                f"{stats['wavg_os']:.2f}" if stats['wavg_os'] is not None else '',
                f"{stats['avg_new_area']:.2f}" if stats['avg_new_area'] is not None else '',
                f"{stats['wavg_new_area']:.2f}" if stats['wavg_new_area'] is not None else '',
                f"{stats['avg_asplos']:.2f}" if stats['avg_asplos'] is not None else '',
                f"{stats['wavg_asplos']:.2f}" if stats['wavg_asplos'] is not None else '',
                r_asplos
            ]
            writer.writerow(row_data)
            
    print(f"Successfully wrote paper stats to {output_file}")

    # Write HotCRP tags file
    ranks_output_file = "data/to-hotcrp/asplos27-sep-paperranks.csv"
    os.makedirs(os.path.dirname(ranks_output_file), exist_ok=True)
    print(f"Writing paper ranks tags to {ranks_output_file}")
    
    bucket_counts = defaultdict(int)
    rank_distribution = defaultdict(int)
    total_papers = 0
    papers_tagged = set()
    
    with open(ranks_output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['paper', 'action', 'tag', 'tag_value'])
        writer.writerow(['all', 'cleartag', 'sc_reject', ''])
        writer.writerow(['all', 'cleartag', 'sc_advance', ''])
        writer.writerow(['all', 'cleartag', 'sc_adjudicate', ''])
        writer.writerow(['all', 'cleartag', ':thinking:', ''])
        
        # Phase 1: Calculate or load percentiles
        paper_to_pctl = {}
        for paper in sorted(computed_stats.keys(), key=int):
            stats = computed_stats[paper]
            pct = stats['pct']
            
            if stats['reviews_count'] == 0:
                continue
                
            final_rank = None
            if pct is not None:
                if args.base_percentiles:
                    final_rank = base_percentiles.get(paper)
                    if final_rank is None:
                        final_rank = interpolate(pct)
                else:
                    final_rank = rank_by_pct.get(pct)
            if final_rank is not None:
                paper_to_pctl[paper] = final_rank

        # Also include R1 papers from base_percentiles if not already present
        if args.base_percentiles:
            for paper in papers_with_r1_assignments:
                if paper not in paper_to_pctl:
                    pctl = base_percentiles.get(paper)
                    if pctl is not None:
                        paper_to_pctl[paper] = pctl

        # Phase 2: Normalize if requested
        if args.normalize_pctl:
            # Sort papers by current pctl, breaking ties by paper ID
            sorted_papers = sorted(paper_to_pctl.keys(), key=lambda p: (paper_to_pctl[p], int(p)))
            N = len(sorted_papers)
            print(f"Normalizing percentiles for {N} papers")
            for i, paper in enumerate(sorted_papers):
                # Calculate new percentile: span 1 to 100
                new_pctl = int((i + 1) / N * 100)
                paper_to_pctl[paper] = new_pctl

        # Phase 3: Write tags
        for paper in sorted(paper_to_pctl.keys(), key=int):
            final_rank = paper_to_pctl[paper]
            total_papers += 1
            rank_distribution[final_rank] += 1
            papers_tagged.add(paper)
            
            # Write pctl tag unless it's an R1 paper and we are not normalizing
            if not args.normalize_pctl and paper in papers_with_r1_assignments:
                pass
            else:
                writer.writerow([paper, 'tag', 'pctl', final_rank])
            
            # Determine bucket tag
            bucket_tag = None
            if paper in papers_with_r1_assignments:
                bucket_tag = 'sc_advance'
            elif computed_stats.get(paper, {}).get('raw_non_vc_reviews_count', 0) >= 3:
                if final_rank > upper_cutoff:
                    bucket_tag = 'sc_advance'
                elif final_rank > lower_cutoff:
                    bucket_tag = 'sc_adjudicate'
                else:
                    bucket_tag = 'sc_reject'
            
            if bucket_tag:
                bucket_counts[bucket_tag] += 1
                writer.writerow([paper, 'tag', bucket_tag, ''])
            
            # Check for large score difference
            overall_scores = [s for s, w in paper_stats[paper]['overall_data']]
            if overall_scores:
                max_score = max(overall_scores)
                min_score = min(overall_scores)
                if max_score - min_score >= 3:
                    writer.writerow([paper, 'tag', ':thinking:', ''])
                    
            # Tag unfrozen papers
            if paper in unfrozen_papers:
                writer.writerow([paper, 'tag', '~~sc_moved', ''])
                
        # Ensure papers in papers_with_r1_assignments get sc_advance tag even if not in paper_to_pctl
        for paper in sorted(papers_with_r1_assignments, key=int):
            if paper not in paper_to_pctl:
                writer.writerow([paper, 'tag', 'sc_advance', ''])
                print(f"Forced sc_advance for paper {paper} (preserved from R1 assignments, no pctl)")
                
    print(f"Successfully wrote paper ranks tags to {ranks_output_file}")

    # Output summary statistics
    print("\nSummary Statistics:")
    print(f"Total papers scored: {total_papers}")
    for bucket in ['sc_advance', 'sc_adjudicate', 'sc_reject']:
        count = bucket_counts[bucket]
        pct_val = (count / total_papers * 100) if total_papers > 0 else 0
        print(f"  {bucket:<15}: {count:3d} papers ({pct_val:.1f}%)")

    def print_range_histogram(title, start, end, distribution, rank_to_scores):
        print(f"\nHistogram for {title} (range {start}-{end}):")
        for r in range(start, end + 1):
            count = distribution.get(r, 0)
            scores = rank_to_scores.get(r, [])
            score_str = ""
            if scores:
                min_score = min(scores)
                max_score = max(scores)
                if min_score == max_score:
                    score_str = f"(Score {min_score:.2f})"
                else:
                    score_str = f"(Score {min_score:.2f}-{max_score:.2f})"
            bar = '*' * count
            print(f"  Rank {r:2d} {score_str:<20}: {count:3d} papers {bar}")

    print_range_histogram(f"Boundary {lower_cutoff}", max(1, lower_cutoff - 5), min(100, lower_cutoff + 5), rank_distribution, rank_to_scores)
    print_range_histogram(f"Boundary {upper_cutoff}", max(1, upper_cutoff - 5), min(100, upper_cutoff + 5), rank_distribution, rank_to_scores)

    # Write timestamped percentiles file
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    percentiles_file = f"data/percentiles-{timestamp}.csv"
    print(f"Writing timestamped percentiles to {percentiles_file}")
    with open(percentiles_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['paper', 'percentile'])
        
        for paper in sorted(computed_stats.keys(), key=int):
            stats = computed_stats[paper]
            if stats['raw_non_vc_reviews_count'] >= 3:
                pct = stats['pct']
                final_rank = rank_by_pct.get(pct)
                if final_rank is not None:
                    writer.writerow([paper, final_rank])
                    
    print(f"Successfully wrote timestamped percentiles to {percentiles_file}")

if __name__ == '__main__':
    main()
