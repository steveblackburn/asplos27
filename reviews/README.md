# Reviews Analysis

This directory contains scripts to analyze reviews, reviewer workloads, activity, and paper outcomes for ASPLOS '27.

The scripts support various stages of the review process, including Rapid Round (RR), Round 1 (R1), and Round 2 (R2) review tracking, progress monitoring, expertise verification, topic breakdown, Vice Chair (VC) management, and percentile ranking computation for HotCRP upload.

## Directory Structure

- `data/from-hotcrp/`: Review exports, logs, assignments, tags, and review ZIP files downloaded from HotCRP.
- `data/to-hotcrp/`: Generated CSV files formatted for HotCRP bulk tag uploads (under **Assignments / Bulk update** or **Settings / Tags**).
- `data/analysis/`: Output CSV files containing aggregated statistics and analytical reports.
- `../assignments/data/`: Shared conference data including TPMS scores, author metadata, PC conflict info, and PC demographics.

---

## Scripts

### `analyize_stragglers.py`

Identifies reviewers with outstanding reviews for Round 1 (R1). It compares primary R1 assignments against submitted reviews (checking for non-empty overall merit or strong ASPLOS paper scores) and outputs a list of stragglers sorted by the number of outstanding reviews.

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyize_stragglers.py [options]
```

**Options:**
- `--reviews`: Path to HotCRP reviews CSV file (default: `data/from-hotcrp/asplos27-sep-reviews.csv`)
- `--assignments`: Path(s) to R1 PC assignments CSV file(s), comma-separated (default: `../assignments/data/to-hotcrp/asplos27-sep-r1-pc-assignments-all.csv`, falling back to batch A + B files)
- `--rejected-papers`: Comma-separated list of papers rejected after initial R1 batch (default: `'84'`)
- `--pcinfo`: Path to PC info CSV file to resolve names and roles (default: `../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv`)
- `--output`: Path to save output CSV file (default: `data/analysis/stragglers.csv`)
- `--zero`: On the console, print only reviewers with zero completed reviews, sorted by Firstname, Lastname (not segregated by PC/ERC)

**Inputs:**
- HotCRP reviews CSV
- R1 PC assignments CSV
- PC info CSV (`asplos27-sep-pcinfo.csv`)

**Outputs:**
- `data/analysis/stragglers.csv`: Reviewer straggler stats (`email`, `name`, `role`, `assigned`, `completed`, `outstanding`).
- Console summary table sorted by outstanding reviews descending (or filtered to zero completed reviews and sorted by Firstname, Lastname when `--zero` is specified).

---

### `analyze_activity.py`

Analyzes reviewer activity during the online discussion period using the HotCRP action log. Tracks the recency of reviewer interaction (comments submitted, reviews edited/updated, general activity) over rolling windows (last 48 hours, 1 week, 2 weeks, 4 weeks, and all time) across reviewer groups (VC, PC, ERC, External). It also flags papers that have had no comments posted since the end of the author response period.

**Usage:**
Run from the repository root directory (or override path options if running from `reviews/`):
```bash
python3 reviews/analyze_activity.py [options]
```

**Options:**
- `--pcinfo`: Path to PC info CSV (default: `assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv`)
- `--log`: Path to HotCRP action log CSV (default: `reviews/data/from-hotcrp/asplos27-sep-log.csv`)
- `--reviews`: Path to HotCRP reviews CSV (default: `reviews/data/from-hotcrp/asplos27-sep-reviews.csv`)
- `--assignments`: Path to assignments CSV (default: `reviews/data/from-hotcrp/asplos27-sep-pcassignments.csv`)
- `--current-time`: Reference current timestamp in ISO format (default: `2026-07-15T12:39:33+10:00`)
- `--author-response-end`: Timestamp marking the end of author response (default: `2026-07-09 23:59:59 -1200`)
- `--output`: Path to output CSV file (default: `reviews/data/analysis/reviewer_activity.csv`)

**Outputs:**
- `reviews/data/analysis/reviewer_activity.csv`: Activity metrics per reviewer sorted by time since last comment or edit.
- Console table of reviewer activity grouped by role.
- Console list of silent papers (no comments since author response deadline) grouped by Vice Chair.

---

### `analyze_expertise.py`

Analyzes reviewer expertise and confidence on completed R1 and R2 reviews. Cross-checks PC assignments against the HotCRP reviews ZIP file to identify pending external reviews and verify that papers have at least 2 high-expertise reviews (expertise score >= 3), taking into account pending R2 and external reviews unless marked as checked by chairs (`#~~chairs-checked-ok`).

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyze_expertise.py [options]
```

**Options:**
- `--reviews`: Path to HotCRP reviews CSV (default: `data/from-hotcrp/asplos27-sep-reviews.csv`)
- `--assignments`: Path to PC assignments CSV (default: `data/from-hotcrp/asplos27-sep-pcassignments.csv`)
- `--reviews-zip`: Path to reviews ZIP export (default: `data/from-hotcrp/asplos27-sep-reviews.zip`)
- `--data-tags`: Path to HotCRP paper data tags CSV (default: `data/from-hotcrp/asplos27-sep-data-tags.csv`)
- `--output`: Path to output HotCRP tags CSV (default: `data/to-hotcrp/asplos27-sep-expertise.csv`)

**Outputs:**
- `data/to-hotcrp/asplos27-sep-expertise.csv`: HotCRP bulk tag update assigning:
  - `~~rev_exp`: Scaled average expertise (`avg_exp * 10`)
  - `~~rev_conf`: Scaled average confidence (`avg_conf * 10`)
  - `reviews-sufficient`: Tagged on papers with at least 3 completed R1/R2/external reviews, at least 2 high-expertise reviews, and no pending reviews (or `#~~chairs-checked-ok`).
  - `needs-r2`: Tagged on papers lacking sufficient reviews (< 3 reviews or < 2 high-expertise reviews) where already-assigned pending R2/external reviews are sufficient to cover the gap.
  - `needs-additional-reviews`: Tagged on papers where completed + pending R2/external reviews do not reach at least 3 total reviews and at least 2 high-expertise reviews.
- Console cross-checking report, listing external reviews and flagged papers.

---

### `analyze_full_reviews.py`

Analyzes full reviews across rounds (R1, R2, MF) to compute weighted paper rankings. Cross-references reviews against the reviews ZIP file and PC assignments. Weights each review's overall merit by reviewer expertise and confidence (`weight = expertise + confidence`), computes paper percentiles, and rescales them to the 70–100 percentile range.

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyze_full_reviews.py [options]
```

**Options:**
- `--reviews`: Path to HotCRP reviews CSV (default: `data/from-hotcrp/asplos27-sep-reviews.csv`)
- `--pcassignments`: Path to PC assignments CSV (default: `data/from-hotcrp/asplos27-sep-pcassignments.csv`)
- `--reviews-zip`: Path to HotCRP reviews ZIP file (default: `data/from-hotcrp/asplos27-sep-reviews.zip`)
- `--output`: Path to output HotCRP tag CSV (default: `data/to-hotcrp/asplos-27-sep-fullreview-paperranks.csv`)

**Outputs:**
- `data/to-hotcrp/asplos-27-sep-fullreview-paperranks.csv`: HotCRP bulk tag file setting the `pctl-fr` tag to integer rescaled percentiles (70–100).
- Console summary of analyzed papers.

---

### `analyze_rr.py`

At the end of the Rapid Round (RR), this script analyzes reviewers' scores and uses the scoring function to give each paper a percentile score (`pctl`) and assign steering committee decision buckets (`sc_advance`, `sc_adjudicate`, `sc_reject`). It averages overall merit and ASPLOS advancement scores (architecture, programming languages, operating systems, new area), computing both unweighted and assignment-weighted averages (weighted by reviewer combined assignment score). Computes the composite `pct` percentile, flags papers with high score variance (`:thinking:`) or unfrozen status (`~~sc_moved`), and outputs HotCRP tags and timestamped percentile snapshots. See [Rapid Round Score Calculation Methodology (`analyze_rr.py`)](#rapid-round-score-calculation-methodology-analyze_rrpy) below for the detailed formulation.

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyze_rr.py [options]
```

**Options:**
- `--threshold <float>`: Target advancement threshold proportion (default: `0.3`, corresponding to 30% advancement with an adjudication window of $\pm 10\%$).
- `--base-percentiles <path>`: Optional path to a base percentiles CSV file (used to freeze/interpolate percentiles).
- `--normalize-pctl`: Normalizes percentiles across the 1–100 range to eliminate drift.

**Inputs:**
- `data/from-hotcrp/asplos27-sep-reviews.csv`
- `../assignments/data/paper-reviewer-combined-scores.csv`
- `../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv`
- `../assignments/data/to-hotcrp/asplos27-sep-rr-to-r1-*.csv`

**Outputs:**
- `data/analysis/paper-stats.csv`: Full paper statistics and weighted metrics.
- `data/to-hotcrp/asplos27-sep-paperranks.csv`: HotCRP tag assignments (`pctl`, `sc_advance`, `sc_adjudicate`, `sc_reject`, `:thinking:`, `~~sc_moved`).
- `data/percentiles-<timestamp>.csv`: Snapshot of paper percentiles with timestamp.
- Console distribution summaries and boundary histograms around the lower and upper cutoffs.

---

### `analyze_reviews.py`

Analyzes reviewer scoring calibration, bias, and completion rates. Integrates review scores with TPMS match scores, assignment combined scores, and PC committee roles (`pc-full` vs `erc`). Calculates per-reviewer averages, overall conference percentiles, and score differences relative to the papers' mean scores to measure reviewer leniency/harshness.

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyze_reviews.py [options]
```

**Options:**
- `--reviews`: Path to HotCRP reviews CSV (default: `data/from-hotcrp/asplos27-sep-reviews.csv`)
- `--tpms`: Path to TPMS CSV (default: `../assignments/data/from-tpms/asplos27-sep-20260928.csv`)
- `--combined`: Path to combined scores CSV (default: `../assignments/data/paper-reviewer-combined-scores.csv`)
- `--pcinfo`: Path to PC info CSV (default: `../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv`)
- `--assignments`: Path to assignments CSV (default: `../assignments/data/to-hotcrp/asplos27-sep-pc-assignments.csv`)
- `--output`: Path to output CSV file (default: `data/analysis/reviewer-stats.csv`)
- `--round`: Review round to analyze: `rr` (Rapid Round, default), `fr` (Full Review), or `all`

**Inputs:**
- `../assignments/data/from-tpms/asplos27-sep-20260928.csv`
- `../assignments/data/paper-reviewer-combined-scores.csv`
- `../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv`
- `../assignments/data/to-hotcrp/asplos27-sep-pc-assignments.csv`
- `data/from-hotcrp/asplos27-sep-reviews.csv`

**Outputs:**
- `data/analysis/reviewer-stats.csv`: Reviewer statistics including review counts, average scores, percentile ranks, and relative score differences (`diff_*`).
- Console histograms showing review completion progress for `pc-full` and `erc` committee members.

---

### `analyze_rr_progression.py`

Analyzes Rapid Round (RR) paper progression rates to Round 1 (R1). Evaluates how advancement rates correlate with paper topics (specifically comparing LLM-focused papers detected via keyword matching in abstracts against non-LLM papers), author countries (inferred from country field, email domains, and institution names), and top submitting institutions.

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyze_rr_progression.py
```

**Inputs:**
- `../assignments/data/from-hotcrp/asplos27-sep-r1-advance.csv`
- `../assignments/data/from-hotcrp/asplos27-sep-abstracts.txt`
- `../assignments/data/from-hotcrp/asplos27-sep-authors.csv`

**Outputs:**
- Console report with detailed progression statistics:
  - LLM vs non-LLM submission counts and advancement rates.
  - Fractional submission and advancement rates broken down by author country.
  - Fractional submission and advancement rates for the top 10 institutions.

---

### `analyze_topics.py`

Analyzes review and advancement statistics aggregated by paper topic. Computes per-topic submission counts, R1 advancement rates, mean percentiles for advanced vs rejected papers, median TPMS scores of assigned reviewers, and mean scores across all review dimensions.

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyze_topics.py
```

**Inputs:**
- `../assignments/data/from-hotcrp/asplos27-sep-topics.csv`
- `../assignments/data/to-hotcrp/asplos27-sep-pc-assignments.csv`
- `../assignments/data/from-tpms/asplos27-sep-20260928.csv`
- `data/from-hotcrp/asplos27-sep-reviews.csv`
- `data/to-hotcrp/asplos27-sep-paperranks.csv`
- `../assignments/data/from-hotcrp/asplos27-sep-r1-advance.csv`

**Outputs:**
- `data/analysis/topic-review-stats.csv`: CSV table containing metrics for each topic (`num_submitted_papers`, `r1_advancement_rate`, `mean_percentile_advance`, `mean_percentile_reject`, `median_tpms`, and average review scores).

---

### `analyze_rr_vc.py`

Analyzes Vice Chair (VC) workloads, progress on adjudicating papers, and agreement between Vice Chair recommendations and steering committee score buckets. Tracks the number of assigned papers ready for adjudication (>= 3 non-VC reviews), completion rate of VC recommendation tags (`vc_rr_advance`, `vc_rr_discuss`, `vc_rr_reject`), and their agreement percentages with initial buckets (`sc_advance`, `sc_adjudicate`, `sc_reject`).

**Usage:**
Run from the `reviews/` directory:
```bash
python3 analyze_rr_vc.py
```

**Inputs:**
- `../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv`
- `../assignments/data/to-hotcrp/asplos27-sep-vc-assignments.csv`
- `data/analysis/paper-stats.csv`
- `../assignments/data/to-hotcrp/asplos27-sep-pc-assignments.csv`
- `../assignments/data/from-tpms/asplos27-sep-20260928.csv`
- `data/from-hotcrp/asplos27-sep-reviews.csv`
- `data/from-hotcrp/asplos27-sep-data-vc-rr-advance.csv`
- `data/from-hotcrp/asplos27-sep-data-vc-rr-discuss.csv`
- `data/from-hotcrp/asplos27-sep-data-vc-rr-reject.csv`

**Outputs:**
- `data/analysis/vc-stats.csv`: VC workload, progress percentage, agreement rates, and reviewer score metrics.
- Console summary of VC recommendation tag counts and percentages.

---

### `vc_meeting_list.py`

Generates an agenda list for Vice Chair meetings. Takes papers tagged for discussion (`vc_rr_discuss`), lists their assigned Vice Chair, and checks PC conflicts to identify any other VCs who have conflicts on each paper, helping manage meeting participation and recusals.

**Usage:**
Run from the `reviews/` directory:
```bash
python3 vc_meeting_list.py
```

**Inputs:**
- `data/from-hotcrp/asplos27-sep-data-vc-rr-discuss.csv`
- `../assignments/data/from-hotcrp/asplos27-sep-pcconflicts.csv`
- `../assignments/data/from-hotcrp/asplos27-sep-pcinfo.csv`
- `../assignments/data/to-hotcrp/asplos27-sep-vc-assignments.csv`

**Outputs:**
- Formatted console table displaying Paper ID, Paper Title, Assigned Vice Chair, and Conflicted Vice Chairs.

---

## Rapid Round Score Calculation Methodology (`analyze_rr.py`)

At the conclusion of the Rapid Round (RR), [`analyze_rr.py`](#analyze_rrpy) analyzes reviewers' scores and computes each paper's composite percentile rank using the methodology described below.

The `pct` column in `paper-stats.csv` is a combined metric used to rank papers. It is calculated as a weighted average of two percentile ranks:

$$pct = \frac{2}{3} \times \text{rank}_{\text{overall}} + \frac{1}{3} \times \text{rank}_{\text{asplos}}$$

Where:
- **`rank_overall`**: The paper's percentile rank (scale 1 to 100) based on its weighted average score for "Overall Strong ASPLOS paper" (`wavg_overall`), weighted by the reviewer's assignment combined score.
- **`rank_asplos`**: The paper's percentile rank (scale 1 to 100) based on its weighted average ASPLOS score (`wavg_asplos`).
- **`avg_asplos`**: For each individual review, the average of the top two scores among the four advancement categories:
  - "Advances computer architecture research"
  - "Advances programming languages research"
  - "Advances operating systems research"
  - "Introduces new area"
  These reviewer scores are then averaged across the paper's reviews (weighted by reviewer combined scores for `wavg_asplos`).

### Percentile Rank & Tie-Breaking

Percentiles are computed based on the proportion of papers falling below or at a given score. To handle ties gracefully and ensure that bins are centered, we use the midpoint of the range of positions for tied scores:

$$\text{midpoint} = \text{count}_{<} + \frac{\text{count}_{=} + 1}{2}$$

$$\text{percentile} = \text{round}\left(\frac{\text{midpoint}}{N} \times 100\right)$$

This ensures that distribution binning reflects genuine score ties rather than arbitrary sorting artifacts.

### Decision Buckets and Tagging

The computed percentile rank is mapped to the `pctl` tag uploaded to HotCRP. For papers with $\ge 3$ non-VC reviews, initial decision buckets are tagged based on the advancement threshold $T$ (`--threshold`, default 0.3 / 30%) with a $\pm 10\%$ adjudication window:

- Upper cutoff $= \text{round}((1 - (T - 0.10)) \times 100)$
- Lower cutoff $= \text{round}((1 - (T + 0.10)) \times 100)$

At the default threshold of $0.3$ ($30\%$ target advancement):
- **`sc_advance`**: $pctl > 80$ ($81\text{--}100$) (or papers already assigned in R1)
- **`sc_adjudicate`**: $61 \le pctl \le 80$ ($30\% \pm 10\%$)
- **`sc_reject`**: $pctl \le 60$ (bottom $60\%$)

If `--threshold 0.4` ($40\%$ target advancement) is specified:
- **`sc_advance`**: $pctl > 70$ ($71\text{--}100$)
- **`sc_adjudicate`**: $51 \le pctl \le 70$ ($40\% \pm 10\%$)
- **`sc_reject`**: $pctl \le 50$ (bottom $50\%$)

Additionally:
- **`:thinking:`**: Tagged when a paper has high reviewer divergence (a difference of $\ge 3$ points between its maximum and minimum overall merit scores).


