from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Urban Air Quality Assistant"
    API_V1_PREFIX: str = "/api/v1"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GOOGLE_AQ_API_KEY: str = ""
    OPENAQ_API_KEY: str = ""
    USE_FIRESTORE: bool = False

    # Domain Constants
    FRESHNESS_THRESHOLD_MINUTES: int = 180
    AQ_CACHE_TTL_SECONDS: int = 900
    WHO_24H_PM25_GUIDELINE: float = 15.0
    WHO_24H_DEI_REFERENCE: float = 360.0  # 15 ug/m3 * 24h

    # Inhalation Rate Multipliers (IR_i)
    IR_MULTIPLIERS: dict[str, float] = {
        "sedentary": 1.0,
        "sleep": 1.0,
        "light_commute": 1.6,
        "moderate": 2.5,
        "vigorous": 4.2,
    }

    # Microenvironment & Protection Penetration Factors (P_i)
    PENETRATION_FACTORS: dict[str, float] = {
        "open_roadway": 1.25,
        "outdoor_unmasked": 1.00,
        "indoor_unfiltered": 0.70,
        "car_ac_recirculate": 0.45,
        "metro_ac": 0.40,
        "outdoor_n95": 0.25,
        "indoor_hepa": 0.20,
    }

    # India GHG Program Emission Factors (kg CO2e / km)
    EMISSION_FACTORS: dict[str, float] = {
        "petrol_sedan": 0.153,
        "motorcycle": 0.0356,
        "bus": 0.0152,
        "metro": 0.0078,
        "walk": 0.0,
        "cycle": 0.0,
        "wfh": 0.0,
    }

    class Config:
        env_file = ".env"


settings = Settings()