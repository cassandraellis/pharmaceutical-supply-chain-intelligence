"""Create the pure Python Glue dependency archive locally."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
(root / '.local').mkdir(exist_ok=True)
with ZipFile(root / '.local/pharma_lib.zip', 'w', ZIP_DEFLATED) as archive:
    for name in ('pipeline.py','sql/__init__.py','sql/load.sql','sql/schema.sql','sql/insights.sql','sql/reconcile.sql'):
        archive.write(root / name, name)
