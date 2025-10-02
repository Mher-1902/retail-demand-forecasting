from sklearn.linear_model import LinearRegression, Ridge, Lasso, ElasticNet
from sklearn.preprocessing import StandardScaler, RobustScaler
from sklearn.impute import SimpleImputer
import pandas as pd
import numpy as np
from typing import Dict, Optional
from ..base_model import BaseForecastingModel
import logging

logger = logging.getLogger(__name__)

class LinearForecastingModel(BaseForecastingModel):
    """
    Linear regression models for demand forecasting.
    
    Teaching value: Linear models are interpretable, fast, and often surprisingly effective.
    They provide a good baseline and help students understand the relationship between
    features and predictions through coefficients.
    
    Supports multiple regularization techniques:
    - Linear Regression: No regularization
    - Ridge: L2 regularization (handles multicollinearity)
    - Lasso: L1 regularization (feature selection)
    - ElasticNet: Combined L1 + L2 regularization
    """
    
    def __init__(self, model_type: str = 'linear', config: Dict = None):
        """
        Initialize linear model with specified type and configuration.
        
        Args:
            model_type: 'linear', 'ridge', 'lasso', or 'elasticnet'
            config: Model configuration including regularization parameters
        """
        super().__init__(f"LinearRegression_{model_type}", config)
        self.model_type = model_type
        self.scaler = None
        self.imputer = None
        
        # Configuration with sensible defaults
        self.use_scaling = config.get('use_scaling', True) if config else True
        self.scaling_method = config.get('scaling_method', 'standard') if config else 'standard'
        self.handle_missing = config.get('handle_missing', True) if config else True
        
        # Initialize the appropriate sklearn model
        if model_type == 'linear':
            self.model = LinearRegression()
            
        elif model_type == 'ridge':
            alpha = config.get('alpha', 1.0) if config else 1.0
            self.model = Ridge(alpha=alpha, random_state=42)
            
        elif model_type == 'lasso':
            alpha = config.get('alpha', 1.0) if config else 1.0
            self.model = Lasso(alpha=alpha, random_state=42, max_iter=1000)
            
        elif model_type == 'elasticnet':
            alpha = config.get('alpha', 1.0) if config else 1.0
            l1_ratio = config.get('l1_ratio', 0.5) if config else 0.5
            self.model = ElasticNet(alpha=alpha, l1_ratio=l1_ratio, random_state=42, max_iter=1000)
            
        else:
            raise ValueError(f"Unknown model_type: {model_type}")
    
    def _prepare_features(self, X: pd.DataFrame, is_training: bool = False) -> np.ndarray:
        X_processed = X.copy()

        if self.handle_missing:
            if is_training:
                self.imputer = SimpleImputer(strategy='median')
                X_processed = pd.DataFrame(
                    self.imputer.fit_transform(X_processed),
                    columns=X_processed.columns,
                    index=X_processed.index,
                )
            else:
                if self.imputer is None:
                    raise ValueError("Imputer not fitted. This suggests an error in training.")
                X_processed = pd.DataFrame(
                    self.imputer.transform(X_processed),
                    columns=X_processed.columns,
                    index=X_processed.index,
                )

        if self.use_scaling:
            if is_training:
                if self.scaling_method == 'standard':
                    self.scaler = StandardScaler()
                elif self.scaling_method == 'robust':
                    self.scaler = RobustScaler()
                else:
                    raise ValueError(f"Unknown scaling method: {self.scaling_method}")
                X_scaled = self.scaler.fit_transform(X_processed)
            else:
                if self.scaler is None:
                    raise ValueError("Scaler not fitted. This suggests an error in training.")
                X_scaled = self.scaler.transform(X_processed)
        else:
            X_scaled = X_processed.values

        return X_scaled

    
    def fit(self, X: pd.DataFrame, y: pd.Series, **kwargs) -> 'LinearForecastingModel':
        self.validate_input(X, y)

        # Use only numeric features
        numeric_cols = X.select_dtypes(include=[np.number]).columns
        X_numeric = X[numeric_cols]

        # Drop columns that are completely missing in training
        valid_cols = X_numeric.columns[X_numeric.notna().any()].tolist()
        if len(valid_cols) < len(X_numeric.columns):
            dropped = set(X_numeric.columns) - set(valid_cols)
            logger.warning(f"Dropping all-missing columns: {list(dropped)}")
        X_numeric = X_numeric[valid_cols]

        # Store final feature set for later
        self.feature_names = X_numeric.columns.tolist()

        # Prepare and fit imputer/scaler
        X_processed = self._prepare_features(X_numeric, is_training=True)
        X_processed = np.nan_to_num(X_processed, nan=0.0, posinf=1e10, neginf=-1e10)

        self.model.fit(X_processed, y)
        self.is_fitted = True
        return self

    
    def predict(self, X: pd.DataFrame, **kwargs) -> np.ndarray:
        if not self.is_fitted:
            raise ValueError("Model must be fitted before prediction")

        # Reindex eval/test data to match training features
        missing_cols = [col for col in self.feature_names if col not in X.columns]
        if missing_cols:
            logger.warning(
                "Missing features at prediction time: %s. Filling with NaNs before imputation.",
                missing_cols,
            )

        X_features = X.reindex(columns=self.feature_names)
        X_features = X_features.apply(pd.to_numeric, errors='coerce')

        X_processed = self._prepare_features(X_features, is_training=False)
        X_processed = np.nan_to_num(X_processed, nan=0.0, posinf=1e10, neginf=-1e10)

        predictions = self.model.predict(X_processed)
        return np.maximum(predictions, 0)

    
    def get_coefficients(self) -> Dict[str, float]:
        """
        Get model coefficients for interpretability.
        
        Teaching value: Understanding which features are most important
        and how they influence predictions is crucial for model trust and debugging.
        """
        if not self.is_fitted:
            raise ValueError("Model must be fitted to get coefficients")
        
        if hasattr(self.model, 'coef_'):
            coefficients = dict(zip(self.feature_names, self.model.coef_))
            
            # Add intercept if available
            if hasattr(self.model, 'intercept_'):
                coefficients['intercept'] = self.model.intercept_
            
            return coefficients
        else:
            return {}
