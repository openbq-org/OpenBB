"""Federal Reserve Bank of Richmond Fifth District Service Sector Survey Model."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.utils.descriptions import QUERY_DESCRIPTIONS
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

SHEET = "Non-Mfg Historical Series"


class FederalReserveRichmondServiceSectorQueryParams(QueryParams):
    """Richmond Fed Fifth District Service Sector Survey Query Parameters."""

    start_date: dateType | None = Field(
        default=None, description=QUERY_DESCRIPTIONS.get("start_date", "")
    )
    end_date: dateType | None = Field(
        default=None, description=QUERY_DESCRIPTIONS.get("end_date", "")
    )


class FederalReserveRichmondServiceSectorData(Data):
    """Richmond Fed Fifth District Service Sector Survey Data."""

    date: dateType = Field(description="The survey month.")
    adjustment: str | None = Field(
        default=None, description="The seasonal adjustment (NSA or SA)."
    )
    horizon: str | None = Field(
        default=None, description="Current conditions or six-month-ahead expectations."
    )


class FederalReserveRichmondServiceSectorFetcher(
    Fetcher[
        FederalReserveRichmondServiceSectorQueryParams,
        list[FederalReserveRichmondServiceSectorData],
    ]
):
    """Richmond Fed Fifth District Service Sector Survey Fetcher."""

    @staticmethod
    def transform_query(
        params: dict[str, Any],
    ) -> FederalReserveRichmondServiceSectorQueryParams:
        """Transform the query params."""
        return FederalReserveRichmondServiceSectorQueryParams(**params)

    @staticmethod
    def extract_data(
        query: FederalReserveRichmondServiceSectorQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Download the service-sector-survey workbook from the Richmond Fed."""
        from openbb_federal_reserve.utils.richmond_surveys import fetch_survey_workbook

        content = fetch_survey_workbook("non_manufacturing")
        if not content:
            raise EmptyDataError("The request was returned empty.")
        return [{"_raw": content}]

    @staticmethod
    def transform_data(
        query: FederalReserveRichmondServiceSectorQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[FederalReserveRichmondServiceSectorData]:
        """Decode the service-sector-survey sheet into wide indicator records."""
        from io import BytesIO

        from openpyxl import load_workbook

        from openbb_federal_reserve.utils.richmond_surveys import parse_survey_wide

        content = data[0]["_raw"]
        book = load_workbook(BytesIO(content), read_only=True)
        try:
            # Preserve the historical sheet if both names are present.
            sheet = SHEET
            if SHEET not in book.sheetnames and "Non-Mfg Series" in book.sheetnames:
                sheet = "Non-Mfg Series"
        finally:
            book.close()
        records = parse_survey_wide(content, sheet, query.start_date, query.end_date)
        return [
            FederalReserveRichmondServiceSectorData.model_validate(record)
            for record in records
        ]
