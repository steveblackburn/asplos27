import csv
import os
import re
from collections import defaultdict

def load_advanced_papers(r1_advance_file):
    advanced = set()
    if not os.path.exists(r1_advance_file):
        print(f"Error: R1 advance file not found: {r1_advance_file}")
        return advanced
    with open(r1_advance_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            advanced.add(row['ID'].strip())
    return advanced

def parse_abstracts_and_detect_llm(abstracts_file):
    llm_flags = {}
    if not os.path.exists(abstracts_file):
        print(f"Error: Abstracts file not found: {abstracts_file}")
        return llm_flags

    with open(abstracts_file, 'r', encoding='utf-8') as f:
        content = f.read()

    submissions = content.split("Submission #")
    
    keywords = [
        r"\bllm\b", 
        r"\bllms\b", 
        r"\blarge language model\b", 
        r"\blarge language models\b",
        r"\bmixture-of-experts\b",
        r"\bmoe\b"
    ]
    patterns = [re.compile(k, re.IGNORECASE) for k in keywords]

    for sub in submissions[1:]:
        lines = sub.strip().split("\n")
        if not lines:
            continue
            
        first_line = lines[0].strip()
        match = re.match(r"^(\d+)", first_line)
        if not match:
            continue
        paper_id = match.group(1)
        
        text_lines = []
        for line in lines:
            line_strip = line.strip()
            if line_strip in ["ASPLOS disciplines", "ASPLOS disciplines - justification", "Topics", "Acknowledgement of ACM Open Access Fees", "Resubmission", "Supplementary material for resubmission"]:
                break
            text_lines.append(line_strip)
            
        full_text = " ".join(text_lines)
        is_llm = any(p.search(full_text) for p in patterns)
        llm_flags[paper_id] = is_llm
        
    return llm_flags

def infer_country(country_col, email, affiliation):
    country_col = (country_col or '').strip().upper()
    if country_col:
        if "CHINA" in country_col or "中国" in country_col: return 'CN'
        if "UNITED STATES" in country_col or "USA" in country_col: return 'US'
        if "KOREA" in country_col: return 'KR'
        if "CANADA" in country_col: return 'CA'
        if "SINGAPORE" in country_col: return 'SG'
        if "INDIA" in country_col: return 'IN'
        if len(country_col) == 2:
            return country_col
        
    email = (email or '').strip().lower()
    affiliation = (affiliation or '').strip().lower()
    
    if email.endswith('.cn'): return 'CN'
    if email.endswith('.kr'): return 'KR'
    if email.endswith('.jp'): return 'JP'
    if email.endswith('.sg'): return 'SG'
    if email.endswith('.ca'): return 'CA'
    if email.endswith('.tw'): return 'TW'
    if email.endswith('.de'): return 'DE'
    if email.endswith('.fr'): return 'FR'
    if email.endswith('.ch'): return 'CH'
    if email.endswith('.uk') or email.endswith('.gb'): return 'GB'
    if email.endswith('.be'): return 'BE'
    if email.endswith('.in'): return 'IN'
    if email.endswith('.il'): return 'IL'
    if email.endswith('.au'): return 'AU'
    if email.endswith('.sa'): return 'SA'
    if email.endswith('.es'): return 'ES'
    if email.endswith('.ae'): return 'AE'
    if email.endswith('.gr'): return 'GR'
    if email.endswith('.dz'): return 'DZ'
    
    cn_keywords = ["tsinghua", "sjtu", "peking", "hust", "fudan", "academy of science", "nankai", "xidian", "zhejiang", "harbin", "buaa", "ict", "china", "chinese"]
    us_keywords = ["mit", "stanford", "berkeley", "harvard", "nyu", "yale", "michigan", "pennsylvania", "pittsburgh", "cornell", "northwestern", "georgia", "george mason", "ucsd", "ucla", "ucsc", "ucr", "davis", "columbia", "illinois", "chicago", "carnegie", "stevens", "arlington", "uta", "utah", "texas", "tamu", "arizona", "oregon", "purdue", "microsoft", "google", "intel", "nvidia", "amd", "facebook", "meta", "ibm", "united states", "usa", "red hat"]
    kr_keywords = ["kaist", "snu", "seoul", "korea", "yonsei", "ewha", "sait", "samsung", "hynix", "etri", "dgist"]
    ca_keywords = ["waterloo", "toronto", "mcgill", "british columbia", "ubc", "mcmaster", "canada"]
    sg_keywords = ["singapore", "nus", "ntu"]
    ch_keywords = ["epfl", "eth", "zurich", "switzerland"]
    gb_keywords = ["oxford", "cambridge", "imperial", "edinburgh", "glasgow", "united kingdom", "uk"]
    be_keywords = ["ghent", "belgium"]
    il_keywords = ["technion", "israel"]
    in_keywords = ["iisc", "iit", "india", "tcs"]
    
    for kw in cn_keywords:
        if kw in affiliation or kw in email: return 'CN'
    for kw in us_keywords:
        if kw in affiliation or kw in email: return 'US'
    for kw in kr_keywords:
        if kw in affiliation or kw in email: return 'KR'
    for kw in ca_keywords:
        if kw in affiliation or kw in email: return 'CA'
    for kw in sg_keywords:
        if kw in affiliation or kw in email: return 'SG'
    for kw in ch_keywords:
        if kw in affiliation or kw in email: return 'CH'
    for kw in gb_keywords:
        if kw in affiliation or kw in email: return 'GB'
    for kw in be_keywords:
        if kw in affiliation or kw in email: return 'BE'
    for kw in il_keywords:
        if kw in affiliation or kw in email: return 'IL'
    for kw in in_keywords:
        if kw in affiliation or kw in email: return 'IN'
        
    return 'UNKNOWN'

def normalize_institution(aff):
    aff = (aff or '').strip().lower()
    if not aff or aff == 'none':
        return 'UNKNOWN'
    
    # Specific key institution mappings
    if "tsinghua" in aff: return "Tsinghua University"
    if "shanghai jiao tong" in aff or "sjtu" in aff or "jiao tong university" in aff: return "Shanghai Jiao Tong University"
    if "peking" in aff or "pku" in aff: return "Peking University"
    if "zhejiang" in aff or "zju" in aff: return "Zhejiang University"
    if "fudan" in aff: return "Fudan University"
    if "university of science and technology of china" in aff or "ustc" in aff: return "USTC"
    if "nankai" in aff: return "Nankai University"
    if "harbin" in aff or "hit" in aff: return "Harbin Institute of Technology"
    if "beihang" in aff or "buaa" in aff: return "Beihang University"
    if "huazhong" in aff or "hust" in aff: return "Huazhong University of Science and Technology"
    if "institute of computing technology" in aff or "ict" in aff: return "ICT, Chinese Academy of Sciences"
    if "institute of automation" in aff: return "Institute of Automation, CAS"
    if "institute of information engineering" in aff: return "Institute of Information Engineering, CAS"
    if "chinese academy of sciences" in aff or "cas" in aff or "ucas" in aff: return "Chinese Academy of Sciences"
    
    if "berkeley" in aff: return "UC Berkeley"
    if "stanford" in aff: return "Stanford University"
    if "mit" in aff or "massachusetts institute of technology" in aff: return "MIT"
    if "harvard" in aff: return "Harvard University"
    if "cornell" in aff: return "Cornell University"
    if "yale" in aff: return "Yale University"
    if "michigan" in aff: return "University of Michigan"
    if "illinois" in aff or "uiuc" in aff: return "UIUC"
    if "carnegie mellon" in aff or "cmu" in aff: return "Carnegie Mellon University"
    if "georgia institute of technology" in aff or "georgia tech" in aff: return "Georgia Tech"
    if "northwestern" in aff: return "Northwestern University"
    if "university of southern california" in aff or "usc" in aff: return "USC"
    if "university of california, san diego" in aff or "ucsd" in aff or "uc san diego" in aff: return "UC San Diego"
    if "university of california, los angeles" in aff or "ucla" in aff or "uc los angeles" in aff: return "UCLA"
    if "university of california, santa cruz" in aff or "ucsc" in aff or "uc santa cruz" in aff: return "UC Santa Cruz"
    if "university of california, riverside" in aff or "ucr" in aff: return "UC Riverside"
    if "university of california, davis" in aff or "ucd" in aff or "uc davis" in aff: return "UC Davis"
    if "university of california, merced" in aff or "uc merced" in aff: return "UC Merced"
    if "columbia" in aff: return "Columbia University"
    if "chicago" in aff: return "University of Chicago"
    
    if "waterloo" in aff: return "University of Waterloo"
    if "toronto" in aff: return "University of Toronto"
    if "mcgill" in aff: return "McGill University"
    if "british columbia" in aff or "ubc" in aff: return "University of British Columbia"
    
    if "kaist" in aff: return "KAIST"
    if "seoul national" in aff or "snu" in aff: return "Seoul National University"
    if "korea university" in aff: return "Korea University"
    if "yonsei" in aff: return "Yonsei University"
    
    if "national university of singapore" in aff or "nus" in aff: return "National University of Singapore"
    if "nanyang" in aff or "ntu" in aff: return "Nanyang Technological University"
    
    if "microsoft" in aff: return "Microsoft"
    if "google" in aff: return "Google"
    if "nvidia" in aff: return "NVIDIA"
    if "amd" in aff: return "AMD"
    if "intel" in aff: return "Intel"
    if "alibaba" in aff: return "Alibaba"
    if "tencent" in aff: return "Tencent"
    if "huawei" in aff: return "Huawei"
    
    if "epfl" in aff: return "EPFL"
    if "eth" in aff or "zurich" in aff: return "ETH Zurich"
    
    words = [w.capitalize() for w in aff.split()]
    return " ".join(words)

def main():
    r1_advance_file = "../assignments/data/from-hotcrp/asplos27-sep-r1-advance.csv"
    abstracts_file = "../assignments/data/from-hotcrp/asplos27-sep-abstracts.txt"
    authors_file = "../assignments/data/from-hotcrp/asplos27-sep-authors.csv"

    print("Loading R1 advanced papers...")
    advanced_papers = load_advanced_papers(r1_advance_file)
    print(f"Found {len(advanced_papers)} advanced papers.")

    print("Parsing abstracts and detecting LLM papers...")
    llm_flags = parse_abstracts_and_detect_llm(abstracts_file)
    print(f"Parsed {len(llm_flags)} total papers from abstracts file.")

    # LLM Stats count
    total_papers = len(llm_flags)
    llm_papers = {p for p, flag in llm_flags.items() if flag}
    non_llm_papers = set(llm_flags.keys()) - llm_papers

    advanced_llm = llm_papers.intersection(advanced_papers)
    advanced_non_llm = non_llm_papers.intersection(advanced_papers)

    total_advanced = len(advanced_papers)
    total_llm = len(llm_papers)
    total_non_llm = len(non_llm_papers)

    rate_overall = (total_advanced / total_papers * 100) if total_papers > 0 else 0.0
    rate_llm = (len(advanced_llm) / total_llm * 100) if total_llm > 0 else 0.0
    rate_non_llm = (len(advanced_non_llm) / total_non_llm * 100) if total_non_llm > 0 else 0.0

    # --------------------------------------------------
    # Country & Institution Analysis
    # --------------------------------------------------
    print("\nParsing authors and analyzing countries and institutions...")
    paper_to_author_countries = defaultdict(list)
    paper_to_author_institutions = defaultdict(list)
    
    with open(authors_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            paper = row['paper']
            email = row['email']
            affiliation = row['affiliation']
            country_col = row.get('country') or ''
            is_contact = (row.get('iscontact') or '').strip().lower()
            
            if is_contact == 'nonauthor':
                continue
                
            country = infer_country(country_col, email, affiliation)
            paper_to_author_countries[paper].append(country)
            
            institution = normalize_institution(affiliation)
            paper_to_author_institutions[paper].append(institution)

    # Accumulators
    country_submitted = defaultdict(float)
    country_advanced = defaultdict(float)
    all_countries = set()
    
    inst_submitted = defaultdict(float)
    inst_advanced = defaultdict(float)
    all_institutions = set()

    for paper in paper_to_author_countries:
        # Process Country
        countries = paper_to_author_countries[paper]
        N_c = len(countries)
        if N_c > 0:
            is_advanced = paper in advanced_papers
            for c in countries:
                country_submitted[c] += (1.0 / N_c)
                if is_advanced:
                    country_advanced[c] += (1.0 / N_c)
                all_countries.add(c)

        # Process Institution
        institutions = paper_to_author_institutions[paper]
        N_i = len(institutions)
        if N_i > 0:
            is_advanced = paper in advanced_papers
            for inst in institutions:
                inst_submitted[inst] += (1.0 / N_i)
                if is_advanced:
                    inst_advanced[inst] += (1.0 / N_i)
                all_institutions.add(inst)

    print("\n==============================================================")
    print("ASPLOS'27 RR PROGRESSION ANALYTICS: LLM VS. NON-LLM PAPERS")
    print("==============================================================")
    print(f"Total Papers Parsed:        {total_papers:4d}")
    print(f"Total Papers Advanced:      {total_advanced:4d} ({rate_overall:.2f}% advancement rate)")
    print("-" * 62)
    print(f"LLM-focused Papers:         {total_llm:4d} ({total_llm / total_papers * 100:.1f}% of all submissions)")
    print(f"  Advanced to R1:           {len(advanced_llm):4d} ({rate_llm:.2f}% advancement rate)")
    print(f"  Rejected:                 {total_llm - len(advanced_llm):4d}")
    print("-" * 62)
    print(f"Non-LLM Papers:             {total_non_llm:4d} ({total_non_llm / total_papers * 100:.1f}% of all submissions)")
    print(f"  Advanced to R1:           {len(advanced_non_llm):4d} ({rate_non_llm:.2f}% advancement rate)")
    print(f"  Rejected:                 {total_non_llm - len(advanced_non_llm):4d}")
    print("==============================================================")
    if rate_non_llm > 0:
        ratio = rate_llm / rate_non_llm
        print(f"LLM papers are {ratio:.2f}x as likely to advance as non-LLM papers.")
    print("================================================ Bios/Stats ===\n")

    # Sort countries by fractional submissions descending
    sorted_countries = sorted(list(all_countries), key=lambda c: country_submitted[c], reverse=True)

    print("==============================================================")
    print("ASPLOS'27 RR PROGRESSION ANALYTICS: BY AUTHOR COUNTRY")
    print("==============================================================")
    print(f"{'Country':<12} {'Fractional Sub':<16} {'Fractional Adv':<16} {'Advancement Rate'}")
    print("-" * 62)
    for c in sorted_countries:
        sub = country_submitted[c]
        adv = country_advanced[c]
        rate = (adv / sub * 100) if sub > 0 else 0.0
        print(f"{c:<12} {sub:14.2f} {adv:14.2f} {rate:15.2f}%")
    print("==============================================================\n")

    # Sort institutions by fractional submissions descending and select Top 10
    sorted_institutions = sorted(list(all_institutions), key=lambda inst: inst_submitted[inst], reverse=True)
    top_10_institutions = sorted_institutions[:10]

    print("==============================================================")
    print("ASPLOS'27 RR PROGRESSION ANALYTICS: TOP 10 INSTITUTIONS BY SUBMISSION")
    print("==============================================================")
    print(f"{'Institution':<32} {'Fractional Sub':<15} {'Fractional Adv':<15} {'Advancement Rate'}")
    print("-" * 78)
    for inst in top_10_institutions:
        sub = inst_submitted[inst]
        adv = inst_advanced[inst]
        rate = (adv / sub * 100) if sub > 0 else 0.0
        print(f"{inst:<32} {sub:13.2f} {adv:13.2f} {rate:14.2f}%")
    print("==============================================================")

if __name__ == '__main__':
    main()
