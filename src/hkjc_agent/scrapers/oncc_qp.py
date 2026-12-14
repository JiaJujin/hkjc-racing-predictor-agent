"""Parse Q/PQ matrix from on.cc raw text."""
import re

def parse_qp_matrix(raw: str, n_horses: int = 12) -> dict:
    """Parse Q and PQ odds matrix.
    Returns {(horse_a, horse_b): {'q': q_odds, 'pq': pq_odds}} for a < b.
    """
    matrix = {}
    
    # Find the Q/PQ section
    idx = raw.find('1\n\t\tQ')
    if idx < 0:
        idx = raw.find('Q\n\t\t')
    if idx < 0:
        return matrix
    
    section = raw[idx:]
    
    # Each row has: row_label, then Q values, then PQ values, then next row_label
    # Q and PQ values are concatenated as: Q_val + PQ_val
    # PQ_val may have a decimal point as separator
    
    # Find all number clusters in the section
    # Pattern: sequence of concatenated Q+PQ pairs like "227.4 419117 7924"
    for horse_a in range(1, n_horses + 1):
        # Find the row for this horse
        row_start = section.find(f'\n{horse_a}\n')
        if row_start < 0:
            continue
        
        # Extract the row content
        row_end = section.find(f'\n{horse_a + 1}\n', row_start + 1)
        if row_end < 0:
            row_end = len(section)
        row_text = section[row_start:row_end]
        
        # Find Q and PQ sub-rows
        q_idx = row_text.find('Q\n')
        pq_idx = row_text.find('PQ\n')
        if q_idx < 0 or pq_idx < 0:
            continue
        
        # Extract numbers between Q and PQ, and after PQ
        q_section = row_text[q_idx + 2:pq_idx].strip()
        pq_section = row_text[pq_idx + 3:].strip()
        # Split by whitespace
        q_parts = q_section.split()
        pq_parts = pq_section.split()
        
        # But wait - the numbers are concatenated across rows.
        # The actual format is: Q_row + PQ_row = concatenated values
        # We need to find the concatenated numbers and split them
        
        # Find concatenated pairs between Q header and next row label
        concat_section = row_text[q_idx:]
        # Extract all concatenated tokens
        tokens = re.findall(r'[\d.]+(?:--)?', concat_section)
        
        # Filter tokens
        pairs = []
        for token in tokens:
            if token == '--' or not token:
                continue
            # Split concatenated token into Q and PQ
            q, pq = _split_qp(token)
            if q is not None:
                pairs.append((q, pq))
        
        # Map to horse_b (starting from horse_a+1)
        for j, (q, pq) in enumerate(pairs):
            horse_b = horse_a + 1 + j
            if horse_b > n_horses:
                break
            matrix[(horse_a, horse_b)] = {'q': q, 'pq': pq}
    
    return matrix


def _split_qp(token: str) -> tuple:
    """Split a concatenated Q+PQ token like '227.4' into (22, 7.4)."""
    # If PQ has decimal, it ends the token
    # "227.4" → find decimal, PQ starts before it? No.
    # Actually the format is: Q_number + PQ_number
    # PQ may have a decimal: "14" + "6.1" = "146.1"
    # PQ may be integer: "79" + "24" = "7924"
    
    token = token.replace(',', '')
    
    # Find decimal point - PQ value is the part starting from before the decimal
    # "146.1": decimal at position 3 (0-indexed: 2). PQ = "6.1" (length 3). Q = "14" (total length 5, minus 3 = 2).
    # Wait: "146.1" has chars: 1,4,6,.,1. Decimal at index 2. 
    # If PQ starts at the decimal minus 1 char: PQ = "6.1" (3 chars), Q = "14" (2 chars). ✓
    
    dot_idx = token.find('.')
    if dot_idx >= 0:
        # PQ has decimal - it's the part from (dot_idx - 1) to end
        pq_start = dot_idx - 1
        if pq_start > 0:
            q_str = token[:pq_start]
            pq_str = token[pq_start:]
            try:
                return float(q_str), float(pq_str)
            except:
                return None, None
    
    # No decimal - try splitting at reasonable positions
    # PQ is usually 2-3 digits
    for pq_len in [3, 2]:
        if len(token) > pq_len:
            try:
                q = float(token[:-pq_len])
                pq = float(token[-pq_len:])
                if q > 1 and pq > 1:
                    return q, pq
            except:
                continue
    
    return None, None


# Test with R5 data
if __name__ == '__main__':
    import urllib.request, sys
    
    race_no = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    url = f'https://racing.on.cc/racing/rat/current/rjrata{race_no:04d}x4.html'
    raw = urllib.request.urlopen(
        urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=15
    ).read().decode('big5', errors='replace')
    
    m = parse_qp_matrix(raw)
    print(f'R{race_no}: {len(m)} Q/PQ pairs')
    
    # Show top predicted horses' QP combos
    # (These would normally come from analysis results)
    for (a, b), odds in sorted(m.items()):
        if odds['pq'] < 20:
            print(f'  #{a}-#{b}: Q={odds["q"]:.0f} PQ={odds["pq"]:.1f}')