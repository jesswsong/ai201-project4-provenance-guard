"""
Run all test cases from test_examples.md through detect() and print results.
"""

import re
from detector import detect


def load_cases(path: str) -> list[tuple[str, str]]:
    """Return list of (header, text) pairs parsed from a markdown file."""
    with open(path) as f:
        content = f.read()

    cases = []
    blocks = re.split(r'\n(?=#)', content.strip())
    for block in blocks:
        lines = block.strip().splitlines()
        header = lines[0].lstrip("#").strip()
        text = "\n".join(lines[1:]).strip().strip('"')
        if text:
            cases.append((header, text))
    return cases


def bar(score: float, width: int = 20) -> str:
    filled = int(score * width)
    return f"[{'█' * filled}{'░' * (width - filled)}] {score:.2f}"


cases = load_cases("test_examples.md")
print(f"Running {len(cases)} test cases...\n")
print("=" * 70)

for i, (header, text) in enumerate(cases, 1):
    print(f"\n[{i}] {header}")
    preview = text[:80].replace("\n", " ")
    print(f"    Text:        \"{preview}{'...' if len(text) > 80 else ''}\"")

    result = detect(text)
    stylo  = result["signals"]["stylometric"]
    llm    = result["signals"]["llm"]

    print(f"    Score:       {bar(result['score'])}  (0=AI · 1=Human)")
    print(f"    Confidence:  {result['confidence']:.2f}")
    print(f"    Attribution: {result['label']}")
    print(f"    LLM:         {llm['raw_score']:.2f} (conf={llm['confidence']:.2f}) — {llm['summary']}")
    print(f"    Stylometric: {stylo['raw_score']:.2f} (conf={stylo['confidence']:.2f})  ttr={stylo['ttr']:.2f}  slv={stylo['slv']:.2f}")
    print("-" * 70)

for i in $(seq 1 10); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:5001/submit \
    -H "Content-Type: application/json" \
    -d '{"text": "This is a test submission for rate limit testing purposes only.", "creator_id": "ratelimit-test"}'
done