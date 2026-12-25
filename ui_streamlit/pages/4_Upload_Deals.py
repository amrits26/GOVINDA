from datetime import date
from io import BytesIO

import streamlit as st
from PIL import Image

from core.db import create_db, get_engine
from core.deal_storage import save_reviewed_deal
from core.document_parser import DEAL_FIELDS, extract_image_text, extract_pdf_text, parse_deal_fields


st.set_page_config(page_title="Upload Deals | GOVINDA", layout="wide")
st.title("Upload Deal Document")
st.caption(
    "Documents are extracted and parsed locally; neither the file nor its text is sent to "
    "Gemini or retained. Only the deal fields you review and save are stored."
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


@st.cache_resource
def get_ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def get_extracted_text(uploaded_file) -> str:
    file_bytes = uploaded_file.getvalue()
    if uploaded_file.type == "application/pdf":
        return extract_pdf_text(file_bytes)
    try:
        with Image.open(BytesIO(file_bytes)) as image:
            image.verify()
    except (OSError, ValueError) as error:
        raise ValueError("The uploaded image is invalid or could not be opened.") from error
    return extract_image_text(file_bytes, get_ocr_engine())


uploaded_file = st.file_uploader(
    "Choose a deal document",
    type=["pdf", "png", "jpg", "jpeg", "webp", "tif", "tiff"],
)

if uploaded_file is not None:
    if st.button("Extract Deal Fields", type="primary"):
        try:
            extracted_text = get_extracted_text(uploaded_file)
        except (RuntimeError, ValueError) as error:
            st.error(str(error))
        except Exception:
            st.error("The document could not be read locally. Check the file and try again.")
        else:
            if not extracted_text:
                st.error("No text was found. Try a clearer scan or enter the deal manually.")
            else:
                st.session_state["deal_document_fields"] = parse_deal_fields(extracted_text)
                st.success("Fields extracted locally. Review and correct every value below.")

fields = st.session_state.get("deal_document_fields")
if fields:
    st.subheader("Review extracted fields")
    st.caption("Unrecognized fields are blank. Verify values against the original document.")
    st.json({field: fields.get(field) for field in DEAL_FIELDS})
    with st.form("deal_document_review"):
        packet_sale_date = fields.get("sale_date")
        reviewed_sale_date = st.date_input(
            "Packet sale date",
            value=packet_sale_date if packet_sale_date else date.today(),
        )
        stock_number = st.text_input("Stock Number", value=fields["stock_number"])
        year = st.number_input(
            "Year",
            min_value=1900,
            max_value=2200,
            value=fields["year"] if fields["year"] is not None else None,
            step=1,
            format="%d",
        )
        model = st.text_input("Model", value=fields["model"])
        sale_price = st.number_input(
            "Sale Price", min_value=0.0, value=fields["sale_price"], step=100.0
        )
        cost = st.number_input("Cost", min_value=0.0, value=fields["cost"], step=100.0)
        trade_allowance = st.number_input(
            "Trade Allowance", min_value=0.0, value=fields["trade_allowance"], step=100.0
        )
        trade_acv = st.number_input(
            "Trade ACV", min_value=0.0, value=fields["trade_acv"], step=100.0
        )
        back_gross = st.number_input(
            "Back Gross", value=fields["back_gross"], step=100.0
        )
        deal_type = st.selectbox("Deal Type", options=["New", "Used"])
        reviewed = st.checkbox("I reviewed these values and confirm this deal may be saved")
        save_clicked = st.form_submit_button("Save Deal")

    if save_clicked:
        missing_fields = [
            label
            for label, value in (
                ("Stock Number", stock_number.strip()),
                ("Year", year),
                ("Model", model.strip()),
                ("Sale Price", sale_price),
                ("Cost", cost),
            )
            if value is None or value == ""
        ]
        if missing_fields:
            st.error(f"Complete the required fields: {', '.join(missing_fields)}.")
        elif not reviewed:
            st.error("Review the deal and check the confirmation box before saving.")
        else:
            try:
                save_reviewed_deal(
                    get_database_engine(),
                    deal_date=reviewed_sale_date,
                    stock_number=stock_number.strip(),
                    year=int(year),
                    model=model.strip(),
                    deal_type=deal_type,
                    sale_price=sale_price,
                    cost=cost,
                    trade_allowance=trade_allowance,
                    trade_acv=trade_acv,
                    back_gross=back_gross,
                )
            except Exception:
                st.error("Deal could not be saved. Check the pay-plan configuration and local database.")
            else:
                st.success(f"Deal {stock_number.strip()} saved.")
                del st.session_state["deal_document_fields"]
