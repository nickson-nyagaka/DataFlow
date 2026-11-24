"""Pytest fixtures for AYP test suite."""

import pytest
import pandas as pd
from pathlib import Path


@pytest.fixture
def synthetic_int_tracker_df() -> pd.DataFrame:
    """Creates a realistic synthetic Integrated Tracker DataFrame."""
    return pd.DataFrame({
        "Region": ["WKR", "WKR", "LER", "LER", "NRR"],
        "County": ["BUSIA", "KISII", "MACHAKOS", "KAJIADO", "TURKANA"],
        "SR Name": ["MIK", "DMVV", "DEK", "GEM", "AICHM"],
        "Sub County": ["Teso", "Kitutu", "Mwala", "Kajiado North", "Turkana West"],
        "Ward": ["Ward 1", "Ward 2", "Ward 3", "Ward 4", "Ward 5"],
        "Age": [16, 22, 25, 14, 27],
        "Sex": ["Female", "F", "Woman", "Female", "Female"],
        "Date of Birth (dd/mm/yyyy)": ["12/05/2008", "10/02/2002", "01/01/1999", "15/03/2010", "20/07/1997"],
        "Date of Enrolment": ["01/01/2024", "02/01/2024", "03/01/2024", "04/01/2024", "05/01/2024"],
        "HIV status at Enrolment": ["Negative", "Negative", "Known Positive", "Negative", "Negative"],
        "PE Name": ["PE Jane", "PE Mary", "PE Alice", "PE Sarah", "PE Grace"],
        "Name of Peer AYP": ["Peer 1", "Peer 2", "Peer 3", "Peer 4", "Peer 5"],
        "PrEP Status": ["N-new", "C- continuing", "None", "R- refill", "N- new"],
        "Tested for HIV": ["Yes", "Yes", "No", "Yes", "Yes"],
        "HIV Results": ["Negative", "Negative", "Known positive", "Positive", "Negative"],
        "ART Initiated": ["No", "No", "Yes", "No", "On art"],
        "Provided with Peer Education": ["Yes", "Yes", "Yes", "Yes", "Yes"],
        "Provided other SRH information": ["Yes", "Yes", "Yes", "Yes", "Yes"],
        "Counseling on Safe Behaviour": ["Yes", "Yes", "Yes", "Yes", "Yes"],
        "STI Screening": ["Yes", "Yes", "Yes", "Yes", "Yes"],
        "TB Screened": ["Yes", "Yes", "Yes", "Yes", "Yes"],
        "Risk Assesment": ["Yes", "Yes", "Yes", "Yes", "Yes"],
        "Number of Condoms Issued": [10, 5, 0, 15, 20],
    })


@pytest.fixture
def synthetic_ayplhiv_df() -> pd.DataFrame:
    """Creates a realistic synthetic AYPLHIV DataFrame with multi-month encounter columns."""
    return pd.DataFrame({
        "Region": ["WKR", "LER"],
        "County": ["KISII", "MACHAKOS"],
        "SR Name": ["DMVV", "DEK"],
        "Sub County": ["Kitutu", "Mwala"],
        "Ward": ["Ward 2", "Ward 3"],
        "CCC Number": ["1234500001", "1234500002"],
        "Name of Client": ["Client A", "Client B"],
        "Age": [22, 25],
        "Sex": ["Female", "Female"],
        "baseline_viral_load": ["LDL", "850 cp/ml"],
        "contacted": ["Yes", "No"],
        "visited": ["No", "Yes"],
        "defaulter_tracing_status": ["On art", "On art"],
    })
