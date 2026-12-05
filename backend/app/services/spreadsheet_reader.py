import pandas as pd


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.fillna("").astype(str)
    df = df.loc[~(df.apply(lambda r: "".join(r).strip() == "", axis=1))]
    df = df.loc[:, ~(df.apply(lambda c: "".join(c).strip() == "", axis=0))]
    return df.reset_index(drop=True)


def _to_text(df: pd.DataFrame) -> str:
    return "\n".join(" | ".join(cell.strip() for cell in row) for row in df.values.tolist())


def read_csv(path: str):
    df, last_err = None, None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            df = pd.read_csv(path, dtype=str, keep_default_na=False,
                             sep=None, engine="python", encoding=enc, header=None)
            break
        except Exception as e:
            last_err = e
    if df is None:
        raise ValueError(f"Corrupted or unreadable CSV: {last_err}")
    df = _clean(df)
    sheets = {"csv": df.values.tolist()}
    pages = [{"page": 1, "method": "table", "text": _to_text(df), "confidence": 100.0}]
    return pages, [], sheets


def read_excel(path: str):
    try:
        book = pd.read_excel(path, sheet_name=None, dtype=str, header=None)
    except Exception as e:
        raise ValueError(f"Corrupted or unreadable Excel file: {e}")
    pages, warnings, sheets = [], [], {}
    for n, (name, df) in enumerate(book.items(), start=1):
        df = _clean(df)
        if df.empty:
            warnings.append(f"Sheet '{name}' is empty")
            continue
        sheets[name] = df.values.tolist()
        pages.append({"page": n, "method": "table", "sheet": name,
                      "text": f"[Sheet: {name}]\n" + _to_text(df), "confidence": 100.0})
    return pages, warnings, sheets
