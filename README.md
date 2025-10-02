# FreshRetailNet Demand Forecasting

Retail demand forecasting project built around the FreshRetailNet-50K hourly sales data. The repo packages everything from raw data hygiene, SQL business intelligence, and feature engineering through to a seven-model benchmark suite with automated hyperparameter search and reporting.

## Project Highlights
- Curated the HuggingFace FreshRetailNet-50K dump into clean train/eval CSVs (`data/raw/`) with consistent datetimes, numeric stock indicators, and business-friendly summaries (see `src/data_loader.py`).
- Authored a full retail analytics SQL workbook (`sql/homework.sql`) answering 30 business questions and delivering reusable views for hourly, store, category, and rhythm insights.
- Engineered multi-scale temporal, categorical, interaction, lag, and rolling statistics features that plug straight into classical ML models (`src/feature_engineering.py`).
- Implemented modular baselines and advanced estimators on top of a common interface (`src/models/`) and wrapped them with reproducible training scripts (`scripts/train_baseline.py`, `scripts/trainer.py`).
- Ran grid-searched, time-series cross-validated experiments across seven models; Lasso emerged as the most balanced performer according to the validation MAE/RMSE/R² mix, and now drives the published forecasts (`models/trained/lasso_*`).

## Dataset & Configuration
- **Source**: FreshRetailNet-50K (hourly grocery demand); raw download hosted on Google Drive — [link](https://drive.google.com/drive/u/0/folders/1BGlNYESpQiwfIQ8ZeLsV5P0zeGeUXuHj).
- **Curated splits**: `data/raw/train.csv`, `data/raw/eval.csv`, plus the original parquet snapshot for lineage.
- **Project config**: `config/config.yaml` centralises paths, preprocessing parameters (lag windows, rolling windows, seasonal periods), model defaults, and CV settings.
- **Entrypoint**: `main.py` quickly validates connectivity to the processed HuggingFace dataset and prints data quality metrics.

## Data Preparation & Feature Engineering
### Ingestion & Cleaning
- `src/data_loader.py` encapsulates dataset access, HuggingFace caching, datetime coercion, and descriptive logging (`load_data`, `get_data_summary`).
- `scripts/train_baseline.py` and `scripts/trainer.py` re-run the loader, optionally subsample the freshest 5% of records (`maybe_subsample` in `scripts/trainer.py`), and drop empty/constant columns before modeling (`prepare_features`).
- Stock status signals are normalised to integers and missing values imputed via median strategies inside the model pipelines, guaranteeing stable training regardless of cold-start products.

### Exploratory Analysis & Business Understanding
- `notebooks/test.ipynb` and `notebooks/plots.ipynb` capture exploratory charts: demand distributions, day-part behaviours, stockout impacts, and weather overlays that guided the engineered features.
- Automated dataset summary (stores, products, time span, stockout ratios, missing data) is available through `FreshRetailDataLoader.get_data_summary` for quick health checks.

### Feature Engineering (`src/feature_engineering.py`)
- **Temporal atlas**: hour/day/week/month markers, cyclical encodings (sine/cosine), categorical day-parts, holiday flags, and Fourier features for both daily (24h) and weekly (168h) seasonality.
- **Cross-sectional rollups**: store/product level averages, volatility, max demand, and product coverage counts to capture structural differences.
- **Lag & rolling signals**: configurable lags (1–21 hours) and rolling mean/std/max/median features across 6/24/168-hour windows, plus a 7-hour stockout ratio and unmet-demand indicator.
- **Interaction terms**: weather-time, promotion-time, and stock-time blends to expose conditional effects.

Result: raw records explode into 80+ explainable predictors while preserving production-safe ordering.

## SQL Analytics Portfolio (`sql/homework.sql`)
- Tackles 30 incremental questions covering scale, temporal rhythms, inventory pain points, promotions, weather sensitivity, and opportunity sizing.
- Creates four reusable analytical views:
  - `hourly_business_summary_ms`: hourly grain with promo/weather flags and activity indicators.
  - `store_performance_dashboard_ms`: store-level KPIs (throughput, stockout exposure, promo lift, consistency).
  - `category_intelligence_ms`: category penetration, promo responsiveness, weather/holiday lift, and lost sales proxies.
  - `business_rhythm_patterns_ms`: time-based intensity classification with staffing guidance.
- Each view is stress-tested with follow-up queries (weekend promo sales, top/bottom stores, high-intensity time windows, etc.), giving analysts a ready-made BI layer.

## Modeling & Experiments
### Model Line-up
1. Seasonal Naive forecaster (`NaiveForecaster`, `src/models/baseline/naive_models.py`).
2. Linear Regression baseline (`LinearForecastingModel`, `src/models/baseline/linear_models.py`).
3. Ridge Regression (grid-searched).
4. Lasso Regression (grid-searched) — **deployed champion**.
5. Decision Tree Regressor.
6. Random Forest Regressor.
7. XGBoost Regressor.

### Training Workflow
- `scripts/train_baseline.py` covers rapid benchmarking with built-in metrics, feature importances, and YAML logging.
- `scripts/trainer.py` upgrades experiments with `TimeSeriesSplit` CV, `GridSearchCV`, shared preprocessing pipelines (imputation + optional scaling), and multi-core execution.
- Hyperparameter grids span regularisation strengths, tree depth, estimator counts, and learning rates; overrides live in `config/config.yaml` but can be injected via CLI.

### Validation Snapshot (Time-series CV)
| Model | Key Params | Val MAE | Val RMSE | Val R² | Notes |
| --- | --- | --- | --- | --- | --- |
| **Lasso** (`models/trained/lasso_best.joblib`) | `alpha=0.01` | **0.287** | **0.535** | **0.922** | Most balanced error profile; selected for deployment. |
| Ridge (`models/trained/ridge_best.joblib`) | `alpha=0.001` | 0.404 | 0.650 | 0.884 | Higher bias than Lasso. |
| Decision Tree (`models/trained/decisiontree_best.joblib`) | `max_depth=None`, `min_samples_split=10` | 0.253 | 0.810 | 0.821 | Lower MAE but unstable variance. |
| Random Forest (`models/trained/randomforest_best.joblib`) | `n_estimators=200`, `max_depth=None` | 0.216 | 0.780 | 0.833 | Strong MAE yet weaker R²; prone to overfitting. |
| XGBoost (`models/trained/xgboost_best.joblib`) | `n_estimators=200`, `learning_rate=0.1`, `max_depth=7`, `subsample=0.8` | 0.242 | 0.892 | 0.782 | Needed more tuning; lagged by RMSE/R². |

Baseline naive and linear runs (see `models/trained/baseline_*_results.yaml`) provide reference MAE/MAPE/SMAPE/MASE figures plus coefficient diagnostics.

### Forecast Deliverables
- Latest horizon predictions: `models/trained/lasso_5day_forecast.csv` (uses the champion Lasso model).
- Persisted artefacts: joblib dumps of every tuned estimator under `models/trained/`, plus YAML summaries for reproducibility.

## Repository Guide
```
PROJECT/
├── config/               # Experiment configuration files
├── data/                 # Curated raw and processed datasets
├── models/trained/       # Saved models, grid-search reports, forecast exports
├── notebooks/            # Exploration & plotting notebooks
├── scripts/              # Training utilities (baseline + grid-search trainer)
├── sql/homework.sql      # Complete SQL analytic workbook & BI views
├── src/
│   ├── data_loader.py    # Data ingestion & summaries
│   ├── feature_engineering.py
│   └── models/           # Base + baseline model implementations
└── main.py               # Quick smoke-test entrypoint
```

## Reproduce & Extend
1. Create a virtualenv and install dependencies (pandas, numpy, scikit-learn, joblib, PyYAML, xgboost optional).
2. Sync the dataset into `data/raw/` or point `config/config.yaml` to your location.
3. Run EDA notebooks for context (`notebooks/`).
4. Train or re-train models:
   - Quick baseline: `python scripts/train_baseline.py --model linear`
   - Grid search (e.g. Lasso): `python scripts/trainer.py --model lasso`
5. Inspect metrics/logs under `models/trained/` and promote the preferred artefact.

## Next Steps
- Expand hyperparameter searches for ensemble models and add calibration metrics.
- Productionise the SQL views into a warehouse schema or dbt project for live dashboards.
- Package the feature engineering and trainer into a CLI or Airflow DAG for scheduled re-training.
- Layer SHAP/feature attribution analysis on the Lasso model for stakeholder explainability.
