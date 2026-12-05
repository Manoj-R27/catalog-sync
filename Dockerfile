# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY catalog_sync ./catalog_sync
# Mount your files at /data:  docker run --rm -v "$PWD:/data" catalog-sync --product /data/p.xlsx --farmer /data/f.xlsx --out-dir /data/output
ENTRYPOINT ["python", "-m", "catalog_sync"]
