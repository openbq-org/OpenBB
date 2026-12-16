"""US Government Treasury Auctions Model."""

from datetime import date as dateType
from typing import Any

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.treasury_auctions import (
    USTreasuryAuctionsData,
    USTreasuryAuctionsQueryParams,
)
from pydantic import Field, model_validator

from openbb_government_us.utils.serializers import OmitNoneMixin, is_null_token


def _normalize_auction_record(record: dict) -> dict:
    """Resolve the published competitive auction date without inventing a date."""
    from datetime import date, datetime

    def parsed(value):
        if value is None or is_null_token(value):
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if not isinstance(value, str):
            raise ValueError("Invalid Treasury auction date")
        value = value.strip()
        try:
            if len(value) == 10:
                return date.fromisoformat(value)
            if len(value) > 10 and value[10] in ("T", " "):
                return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError as exc:
            raise ValueError("Invalid Treasury auction date") from exc
        raise ValueError("Invalid Treasury auction date")

    dates = [
        parsed(record.get(key))
        for key in ("auctionDate", "auction_date", "competitiveAuctionCloseDate")
    ]
    present = [value for value in dates if value is not None]
    if present and any(value != present[0] for value in present[1:]):
        raise ValueError("Conflicting Treasury auction dates")
    result = dict(record)
    result.pop("auctionDate", None)
    result.pop("auction_date", None)
    if present:
        result["auctionDate"] = present[0].isoformat()
    return result


class UsTreasuryAuctionsQueryParams(USTreasuryAuctionsQueryParams):
    """US Government Treasury Auctions Query.

    Source: https://www.treasurydirect.gov/
    """

    __alias_dict__ = {
        "security_type": "type",
        "page_size": "pagesize",
        "page_num": "pagenum",
        "start_date": "startDate",
        "end_date": "endDate",
    }


class UsTreasuryAuctionsData(OmitNoneMixin, USTreasuryAuctionsData):
    """US Government Treasury Auctions Data."""

    __alias_dict__ = {
        "issue_date": "issueDate",
        "security_type": "securityType",
        "security_term": "securityTerm",
        "maturity_date": "maturityDate",
        "interest_rate": "interestRate",
        "cpi_on_issue_date": "refCpiOnIssueDate",
        "cpi_on_dated_date": "refCpiOnDatedDate",
        "announcement_date": "announcementDate",
        "auction_date": "auctionDate",
        "auction_date_year": "auctionDateYear",
        "dated_date": "datedDate",
        "first_payment_date": "firstInterestPaymentDate",
        "accrued_interest_per_100": "accruedInterestPer100",
        "accrued_interest_per_1000": "accruedInterestPer1000",
        "adjusted_accrued_interest_per_100": "adjustedAccruedInterestPer100",
        "adjusted_accrued_interest_per_1000": "adjustedAccruedInterestPer1000",
        "adjusted_price": "adjustedPrice",
        "allocation_percentage": "allocationPercentage",
        "allocation_percentage_decimals": "allocationPercentageDecimals",
        "announced_cusip": "announcedCusip",
        "auction_format": "auctionFormat",
        "avg_median_discount_rate": "averageMedianDiscountRate",
        "avg_median_investment_rate": "averageMedianInvestmentRate",
        "avg_median_price": "averageMedianPrice",
        "avg_median_discount_margin": "averageMedianDiscountMargin",
        "avg_median_yield": "averageMedianYield",
        "back_dated": "backDated",
        "back_dated_date": "backDatedDate",
        "bid_to_cover_ratio": "bidToCoverRatio",
        "call_date": "callDate",
        "called_date": "calledDate",
        "cash_management_bill": "cashManagementBillCMB",
        "closing_time_competitive": "closingTimeCompetitive",
        "closing_time_non_competitive": "closingTimeNoncompetitive",
        "competitive_accepted": "competitiveAccepted",
        "competitive_accepted_decimals": "competitiveBidDecimals",
        "competitive_tendered": "competitiveTendered",
        "competitive_tenders_accepted": "competitiveTendersAccepted",
        "corp_us_cusip": "corpusCusip",
        "cpi_base_reference_period": "cpiBaseReferencePeriod",
        "currently_outstanding": "currentlyOutstanding",
        "direct_bidder_accepted": "directBidderAccepted",
        "direct_bidder_tendered": "directBidderTendered",
        "est_amount_of_publicly_held_maturing_security": "estimatedAmountOfPubliclyHeldMaturingSecuritiesByType",
        "fima_included": "fimaIncluded",
        "fima_non_competitive_accepted": "fimaNoncompetitiveAccepted",
        "fima_non_competitive_tendered": "fimaNoncompetitiveTendered",
        "first_interest_period": "firstInterestPeriod",
        "first_interest_payment_date": "firstInterestPaymentDate",
        "floating_rate": "floatingRate",
        "frn_index_determination_date": "frnIndexDeterminationDate",
        "frn_index_determination_rate": "frnIndexDeterminationRate",
        "high_discount_rate": "highDiscountRate",
        "high_investment_rate": "highInvestmentRate",
        "high_price": "highPrice",
        "high_discount_margin": "highDiscountMargin",
        "high_yield": "highYield",
        "index_ratio_on_issue_date": "indexRatioOnIssueDate",
        "indirect_bidder_accepted": "indirectBidderAccepted",
        "indirect_bidder_tendered": "indirectBidderTendered",
        "interest_payment_frequency": "interestPaymentFrequency",
        "low_discount_rate": "lowDiscountRate",
        "low_investment_rate": "lowInvestmentRate",
        "low_price": "lowPrice",
        "low_discount_margin": "lowDiscountMargin",
        "low_yield": "lowYield",
        "maturing_date": "maturingDate",
        "max_competitive_award": "maximumCompetitiveAward",
        "max_non_competitive_award": "maximumNoncompetitiveAward",
        "max_single_bid": "maximumSingleBid",
        "min_bid_amount": "minimumBidAmount",
        "min_strip_amount": "minimumStripAmount",
        "min_to_issue": "minimumToIssue",
        "multiples_to_bid": "multiplesToBid",
        "multiples_to_issue": "multiplesToIssue",
        "nlp_exclusion_amount": "nlpExclusionAmount",
        "nlp_reporting_threshold": "nlpReportingThreshold",
        "non_competitive_accepted": "noncompetitiveAccepted",
        "non_competitive_tenders_accepted": "noncompetitiveTendersAccepted",
        "offering_amount": "offeringAmount",
        "original_cusip": "originalCusip",
        "original_dated_date": "originalDatedDate",
        "original_issue_date": "originalIssueDate",
        "original_security_term": "originalSecurityTerm",
        "pdf_announcement": "pdfFilenameAnnouncement",
        "pdf_competitive_results": "pdfFilenameCompetitiveResults",
        "pdf_non_competitive_results": "pdfFilenameNoncompetitiveResults",
        "pdf_special_announcement": "pdfFilenameSpecialAnnouncement",
        "price_per_100": "pricePer100",
        "primary_dealer_accepted": "primaryDealerAccepted",
        "primary_dealer_tendered": "primaryDealerTendered",
        "security_term_day_month": "securityTermDayMonth",
        "security_term_week_year": "securityTermWeekYear",
        "soma_accepted": "somaAccepted",
        "soma_holdings": "somaHoldings",
        "soma_included": "somaIncluded",
        "soma_tendered": "somaTendered",
        "standard_payment_per_1000": "standardInterestPaymentPer1000",
        "tiin_conversion_factor_per_1000": "tiinConversionFactorPer1000",
        "total_accepted": "totalAccepted",
        "total_tendered": "totalTendered",
        "treasury_retail_accepted": "treasuryRetailAccepted",
        "treasury_retail_tenders_accepted": "treasuryRetailTendersAccepted",
        "unadjusted_accrued_interest_per_1000": "unadjustedAccruedInterestPer1000",
        "unadjusted_price": "unadjustedPrice",
        "updated_timestamp": "updatedTimestamp",
        "xml_announcement": "xmlFilenameAnnouncement",
        "xml_competitive_results": "xmlFilenameCompetitiveResults",
        "xml_special_announcement": "xmlFilenameSpecialAnnouncement",
        "tint_cusip1": "tintCusip1",
        "tint_cusip2": "tintCusip2",
        "tint_cusip1_due_date": "tintCusip1DueDate",
        "tint_cusip2_due_date": "tintCusip2DueDate",
    }

    tint_cusip1_due_date: dateType | None = Field(
        default=None,
        description="Tint CUSIP 1 due date.",
    )
    tint_cusip2_due_date: dateType | None = Field(
        default=None,
        description="Tint CUSIP 2 due date.",
    )

    @model_validator(mode="before")
    @classmethod
    def _normalize_percent(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Normalize percent values."""
        for k, v in data.items():
            if (
                k.endswith("Rate")
                or k.endswith("Yield")
                or k.endswith("Margin")
                or k.endswith("Percentage")
                or "spread" in k.lower()
            ):
                if v not in ["Yes", "No", None, ""]:
                    data[k] = float(v) / 100 if v else None
                else:
                    data[k] = v if v in ["Yes", "No"] else None
        return data


class UsTreasuryAuctionsFetcher(
    Fetcher[
        UsTreasuryAuctionsQueryParams,
        list[UsTreasuryAuctionsData],
    ]
):
    """Transform the query, extract and transform the data from the us treasury endpoints."""

    @staticmethod
    def transform_query(
        params: dict[str, Any],
    ) -> UsTreasuryAuctionsQueryParams:
        """Transform query params."""
        return UsTreasuryAuctionsQueryParams(**params)

    @staticmethod
    def extract_data(
        query: UsTreasuryAuctionsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Extract the raw data from Treasury Direct API."""
        from numpy import nan  # noqa
        from pandas import DataFrame
        from openbb_core.provider.utils.helpers import (
            get_querystring,
            make_request,
        )

        base_url = "https://www.treasurydirect.gov/TA_WS/securities/search?"

        security_dict = {
            "bill": "Bill",
            "note": "Note",
            "bond": "Bond",
            "cmb": "CMB",
            "tips": "TIPS",
            "frn": "FRN",
        }

        _query = query.model_dump()
        _query["startDate"] = (
            _query["startDate"].strftime("%m/%d/%Y") if query.start_date else None
        )
        _query["endDate"] = (
            _query["endDate"].strftime("%m/%d/%Y") if _query["endDate"] else None
        )
        _query["type"] = security_dict.get(_query["type"], _query["type"])
        query_string = get_querystring(_query, [])

        url = base_url + query_string + "&format=json"
        r = make_request(url)
        if r.status_code != 200:
            raise OpenBBError(f"{r.status_code}")
        data = DataFrame(r.json())
        results = data.replace({nan: None, "": None}).to_dict(orient="records")

        return results

    @staticmethod
    def transform_data(
        query: UsTreasuryAuctionsQueryParams,
        data: list[dict],
        **kwargs: Any,
    ) -> list[UsTreasuryAuctionsData]:
        """Transform the data."""

        return [
            UsTreasuryAuctionsData.model_validate(_normalize_auction_record(d))
            for d in data
        ]
