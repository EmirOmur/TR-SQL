import argparse, json, random
from collections import Counter
from pathlib import Path


def select(source: Path, output: Path, n: int = 500, seed: int = 42):
    examples = json.loads(source.read_text(encoding='utf-8'))
    if len(examples) < n:
        raise ValueError(f'Need {n} questions, found {len(examples)}')
    rng = random.Random(seed)
    indices = sorted(rng.sample(range(len(examples)), n))
    selected = [{
        'id': f'spider_dev_{idx:04d}',
        'source_index': idx,
        'db_id': examples[idx]['db_id'],
        'question_en': examples[idx]['question'],
        'question_tr': '',
        'gold_sql': examples[idx]['query'],
        'translation_status': 'pending',
        'reviewer': '',
        'review_notes': ''
    } for idx in indices]
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('w', encoding='utf-8') as f:
        for row in selected:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print(f'Selected {len(selected)} of {len(examples)}; {len(set(x["db_id"] for x in selected))} databases')
    print('NOTE: This is seeded random selection, not difficulty-stratified. Add stratification after computing hardness labels with the official Spider parser.')
    print(f'Output: {output}')

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, default=Path('data/spider/dev.json'))
    p.add_argument('--output', type=Path, default=Path('data/turkish/spider_500.jsonl'))
    p.add_argument('--n', type=int, default=500)
    p.add_argument('--seed', type=int, default=42)
    a = p.parse_args()
    select(a.source, a.output, a.n, a.seed)
