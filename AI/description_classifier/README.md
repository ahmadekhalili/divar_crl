# Persian real estate ad classifier

Use the ad text to estimate whether an agency or a private individual wrote it. The result cannot verify property ownership.

## Run locally

Use Python 3.12 or 3.13. Run these commands from the repository root.

```sh
python -m pip install -r AI/description_classifier/requirements.txt
python -m django runserver 127.0.0.1:8000 --settings=AI.description_classifier.local_settings
```

Open [the classifier](http://127.0.0.1:8000/classifier/). It runs on your CPU without PostgreSQL, Redis, or external APIs.

1. **Train** — In the first tab, upload a labeled CSV and check the class counts. Click the button below the file to validate the data and train the model.
2. **Evaluate** — Check Macro F1 and the confusion matrix. Rows show actual labels and columns show predictions.
3. **Predict** — In the second tab, paste the full ad and click the button below it. The app reuses the saved model on later visits.

## Prepare the CSV

Start with the [CSV header](data/raw/ads.example.csv). Save as UTF-8. Keep the original text, including emojis and line breaks. Put text containing commas or line breaks in double quotes.

```csv
id,text,label,group_id
1,"مشاور املاک بهار، برای بازدید با دفتر هماهنگ کنید",agency,g1
2,"مالک هستم و خودم عصرها برای بازدید در منزل هستم",private,g2
3,"آپارتمان ۸۰ متری، طبقه دوم",unknown,
```

- Give each row a unique `id`. Only `text` goes into the model.
- Use `unknown` when the writing gives too few clues. These rows are excluded from training and evaluation.
- `group_id` is optional. Give reposts and related ads the same group ID so they stay together. The app groups identical normalized texts automatically.

The default split needs **at least six independent groups per class** for `agency` and `private`. Uneven groups may require more. The three rows above only show the format.

## How it works

The app checks the CSV, reserves about 20% for testing, and runs five-fold validation on the rest. Hazm cleans the words while a separate character pass keeps the original formatting. The model uses TF-IDF and a linear SVM to learn from both.

- **Macro F1** gives both classes equal weight. Higher is better, but small test sets can give unstable scores.
- **Needs review** means the decision score is close to the boundary. The threshold comes from validation data. The score is not a probability.
- **Privacy** — Keep `data/` and `artifacts/` private. Uploads are saved separately from `data/raw/ads.csv`. The error report includes full ad text.

## Optional terminal commands

Run these from `AI/description_classifier`. Settings live in [baseline.yaml](configs/baseline.yaml).

```sh
# Audit and train on data/raw/ads.csv
python -m src.audit_data --config configs/baseline.yaml
python -m src.train --config configs/baseline.yaml

# Recheck the saved model on its original test set
python -m src.evaluate --config configs/baseline.yaml
python -m src.predict --model artifacts/models/latest.joblib --text "مالک هستم و عصرها برای بازدید در منزل هستم"
```

Training replaces the latest model and reports. In `artifacts/reports/`, check `audit.json` for data issues and `near_duplicates.csv` for similar ads that may need a shared group ID.

## Use in another Django project

Copy `description_classifier/` next to `manage.py`, install its requirements, and add `"description_classifier"` to `INSTALLED_APPS`. Enable `APP_DIRS` and `django.contrib.staticfiles`. In the project URL file, add the route below.

```python
from django.urls import include, path

urlpatterns += [path("", include("description_classifier.urls"))]
```

The view accepts local requests only. Retrain if the Python package path changes.
