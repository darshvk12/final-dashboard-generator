import sys
import json
from pathlib import Path

# ensure backend is importable
sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
import asyncio

from simple_server import clean_and_normalize, generate_visualizations
from eda import generate_eda


def read_file_to_df(path: Path):
    import pandas as pd
    if path.suffix.lower() in ['.xls', '.xlsx']:
        # specify engine explicitly to avoid pandas engine detection issues
        return pd.read_excel(path, engine='openpyxl')
    else:
        return pd.read_csv(path)


if __name__ == '__main__':
    # use provided path or default to first upload
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    uploads = Path(__file__).parent / 'uploads'
    if arg:
        p = Path(arg)
    else:
        # pick the first file in uploads
        files = sorted(list(uploads.glob('*')))
        if not files:
            print('No files in uploads/ to analyze')
            sys.exit(2)
        p = files[0]

    print('Analyzing file:', p)
    df = read_file_to_df(p)

    cleaned, info = clean_and_normalize(df)
    eda = generate_eda(cleaned)

    # prepare payload for generate_visualizations (call the endpoint logic directly)
    csv_text = cleaned.to_csv(index=False)
    payload = {'datasetId': 'local_test', 'content': csv_text}

    # call the async endpoint function
    resp = asyncio.run(generate_visualizations(payload))

    # JSONResponse -> body
    try:
        body = resp.body.decode()
        out = json.loads(body)
    except Exception:
        # fallback if it's already a dict
        try:
            out = resp
        except Exception as ex:
            out = {'error': str(ex)}

    # include cleaning info and eda
    out['clean_info'] = info
    out['eda_local'] = eda

    out_path = Path(__file__).parent / 'eda_visualizations_output.json'
    out_path.write_text(json.dumps(out, indent=2, default=str))
    print('Wrote output to', out_path)
