import sys
sys.path.append("/home/rog/Documents/PROJECT")
import argparse
import logging
import os
from typing import Any, Dict, Tuple, Optional

import joblib
import yaml
import pandas as pd
import numpy as np

from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, Lasso, ElasticNet
from sklearn.tree import DecisionTreeRegressor
from sklearn.ensemble import RandomForestRegressor

# Optional XGBoost import
try:
    from xgboost import XGBRegressor
    HAS_XGBOOST = True
except ImportError:
    HAS_XGBOOST = False

from src.feature_engineering import FeatureEngineer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


DEFAULT_PARAM_GRID: Dict[str, Dict[str, Any]] = {
    "ridge": {"alpha": [0.001, 0.01, 0.1, 1, 10, 100]},
    "lasso": {"alpha": [0.001, 0.01, 0.1, 1, 10]},
    "elasticnet": {
        "alpha": [0.001, 0.01, 0.1, 1, 10],
        "l1_ratio": [0.1, 0.5, 0.7, 0.9],
    },
    "decisiontree": {
        "max_depth": [3, 5, 10, None],
        "min_samples_split": [2, 5, 10],
    },
    "randomforest": {
        "n_estimators": [100, 200],
        "max_depth": [5, 10, None],
        "min_samples_split": [2, 5],
    },
    "xgboost": {
        "n_estimators": [100, 200],
        "learning_rate": [0.01, 0.1],
        "max_depth": [3, 5, 7],
        "subsample": [0.8, 1.0],
    },
}


def maybe_subsample(df: pd.DataFrame, datetime_col: str, fraction: Optional[float]) -> pd.DataFrame:
    """Keep only the most recent fraction of rows when requested."""
    if fraction is None or not (0 < fraction < 1):
        return df

    if datetime_col not in df.columns:
        logger.warning("Datetime column '%s' not found; skipping subsample.", datetime_col)
        return df

    rows_to_keep = max(1, int(len(df) * fraction))
    logger.info(
        "Subsampling training data to the most recent %d of %d rows (~%.1f%%).",
        rows_to_keep,
        len(df),
        fraction * 100,
    )
    return df.sort_values(datetime_col).tail(rows_to_keep).reset_index(drop=True)


def prepare_features(
    train_df: pd.DataFrame,
    eval_df: pd.DataFrame,
    target_col: str,
) -> Tuple[pd.DataFrame, pd.Series, pd.DataFrame, pd.Series]:
    """Extract aligned numeric feature matrices and targets for training/validation."""
    X_train = train_df.drop(columns=[target_col])
    y_train = train_df[target_col]
    X_val = eval_df.drop(columns=[target_col])
    y_val = eval_df[target_col]

    numeric_cols = X_train.select_dtypes(include=[np.number]).columns.tolist()
    if not numeric_cols:
        raise ValueError("No numeric features available after feature engineering.")

    X_train = X_train[numeric_cols]
    X_val = X_val.reindex(columns=numeric_cols, fill_value=0.0)

    all_nan_cols = [col for col in X_train if X_train[col].isna().all()]
    if all_nan_cols:
        logger.info("Dropping %d all-NaN features.", len(all_nan_cols))
        X_train = X_train.drop(columns=all_nan_cols)
        X_val = X_val.drop(columns=all_nan_cols)

    constant_cols = [col for col in X_train if X_train[col].nunique(dropna=True) <= 1]
    if constant_cols:
        logger.info("Dropping %d near-constant features.", len(constant_cols))
        X_train = X_train.drop(columns=constant_cols)
        X_val = X_val.drop(columns=constant_cols)

    if X_train.empty:
        raise ValueError("No usable numeric features remain after cleanup.")

    non_null_mask = y_train.notna()
    if non_null_mask.sum() != len(y_train):
        dropped = len(y_train) - non_null_mask.sum()
        logger.warning("Dropping %d rows with missing target values.", dropped)
        X_train = X_train.loc[non_null_mask]
        y_train = y_train.loc[non_null_mask]

    feature_cols = X_train.columns.tolist()
    X_val = X_val.reindex(columns=feature_cols, fill_value=0.0)

    X_train = X_train.astype(np.float32)
    X_val = X_val.astype(np.float32)
    y_train = y_train.astype(np.float32)
    y_val = y_val.astype(np.float32)

    logger.info(
        "Prepared matrices: train=%s, val=%s with %d features.",
        X_train.shape,
        X_val.shape,
        len(feature_cols),
    )
    return X_train, y_train, X_val, y_val


def build_pipeline_and_grid(
    model_type: str,
    training_cfg: Dict[str, Any],
) -> Tuple[Pipeline, Dict[str, Any]]:
    """Create the estimator pipeline and parameter grid for the requested model."""
    random_state = training_cfg.get("random_state", 42)
    max_iter = training_cfg.get("max_iter", 5000)

    if model_type == "ridge":
        regressor = Ridge()
    elif model_type == "lasso":
        regressor = Lasso(max_iter=max_iter, random_state=random_state)
    elif model_type == "elasticnet":
        regressor = ElasticNet(max_iter=max_iter, random_state=random_state)
    elif model_type == "decisiontree":
        regressor = DecisionTreeRegressor(random_state=random_state)
    elif model_type == "randomforest":
        regressor = RandomForestRegressor(random_state=random_state, n_jobs=-1)
    elif model_type == "xgboost":
        if not HAS_XGBOOST:
            raise ImportError("xgboost is not installed. Run `pip install xgboost`.")
        regressor = XGBRegressor(
            random_state=random_state,
            n_jobs=-1,
            tree_method="hist",  # faster training
        )
    else:
        raise ValueError(f"Unsupported model type: {model_type}")

    # Apply param grid (custom overrides or defaults)
    overrides = training_cfg.get("param_grid", {}).get(model_type)
    if overrides:
        param_grid = {f"regressor__{k}": v for k, v in overrides.items()}
    else:
        base_grid = DEFAULT_PARAM_GRID[model_type]
        param_grid = {f"regressor__{k}": v for k, v in base_grid.items()}

    # Only scale for linear models
    scaler = StandardScaler() if model_type in ["ridge", "lasso", "elasticnet"] else "passthrough"

    pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", scaler),
            ("regressor", regressor),
        ]
    )

    return pipeline, param_grid


def evaluate_model(model, X_val, y_val):
    preds = model.predict(X_val)
    mae = mean_absolute_error(y_val, preds)
    mse = mean_squared_error(y_val, preds)
    rmse = float(np.sqrt(mse if mse >= 0 else 0))
    r2 = r2_score(y_val, preds)
    return {"MAE": mae, "RMSE": rmse, "R2": r2}


def main(config_path: str, model_type: str):
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    data_cfg = config["data"]
    training_cfg = config.get("training", {})

    logger.info("Training with model type: %s", model_type)

    datetime_col = data_cfg["datetime_column"]
    train_df = pd.read_csv(data_cfg["dataset"], parse_dates=[datetime_col])
    eval_df = pd.read_csv(data_cfg["eval"], parse_dates=[datetime_col])

    train_df = maybe_subsample(train_df, datetime_col, data_cfg.get("fracture"))

    feature_engineer = FeatureEngineer(config["preprocessing"])
    train_features = feature_engineer.engineer_all_features(train_df)
    eval_features = feature_engineer.engineer_all_features(eval_df)

    target_col = data_cfg["target_column"]
    X_train, y_train, X_val, y_val = prepare_features(train_features, eval_features, target_col)

    pipeline, param_grid = build_pipeline_and_grid(model_type, training_cfg)

    requested_n_jobs = training_cfg.get("n_jobs")
    if isinstance(requested_n_jobs, int) and requested_n_jobs > 0:
        n_jobs = requested_n_jobs
    else:
        cpu_count = os.cpu_count() or 1
        n_jobs = max(1, min(4, cpu_count // 2))

    pre_dispatch = training_cfg.get("pre_dispatch")
    if pre_dispatch is None:
        pre_dispatch = n_jobs

    n_splits = training_cfg.get("cv_folds", 3)
    max_possible = max(2, len(X_train) - 1)
    if len(X_train) <= 2:
        raise ValueError("Not enough training samples after preprocessing.")
    if n_splits > max_possible:
        logger.warning("Reducing cv_folds from %d to %d due to dataset size.", n_splits, max_possible)
        n_splits = max_possible

    cv = TimeSeriesSplit(n_splits=n_splits)

    grid = GridSearchCV(
        estimator=pipeline,
        param_grid=param_grid,
        scoring="neg_mean_absolute_error",
        cv=cv,
        n_jobs=n_jobs,
        verbose=1,
        refit=True,
        pre_dispatch=pre_dispatch,
        return_train_score=False,
    )

    logger.info(
        "Starting grid search: model=%s, n_jobs=%d, cv_folds=%d, param_grid=%s",
        model_type,
        n_jobs,
        n_splits,
        {k: len(v) for k, v in param_grid.items()},
    )
    grid.fit(X_train, y_train)

    logger.info("Best params: %s", grid.best_params_)
    logger.info("Best CV score (neg MAE): %.4f", grid.best_score_)

    best_model = grid.best_estimator_
    val_metrics = evaluate_model(best_model, X_val, y_val)
    logger.info("Validation metrics: %s", val_metrics)

    os.makedirs("models/trained", exist_ok=True)
    model_path = f"models/trained/{model_type}_best.joblib"
    joblib.dump(best_model, model_path)
    logger.info("Saved best %s model to %s", model_type, model_path)

    results_path = f"models/trained/{model_type}_results.yaml"
    with open(results_path, "w", encoding="utf-8") as f:
        yaml.dump({"best_params": grid.best_params_, "val_metrics": val_metrics}, f)

    logger.info("Training complete ✅")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="config/config.yaml")
    parser.add_argument(
        "--model",
        type=str,
        choices=["ridge", "lasso", "elasticnet", "decisiontree", "randomforest", "xgboost"],
        required=True,
    )
    args = parser.parse_args()

    main(args.config, args.model)
