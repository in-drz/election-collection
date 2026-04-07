import streamlit as st
import pdfplumber
from pypdf import PdfReader, PdfWriter
import pandas as pd
import re
import io

st.set_page_config(page_title="Election Factory", layout="centered")
st.title("🗳️ Election Data Factory")
st.write("Upload a raw PDF to sort pages and generate all reports.")

uploaded_file = st.file_uploader("Upload Raw Election PDF", type="pdf")

if uploaded_file:
    if st.button("Process All Data"):
        with st.status("🏗️ Building reports...", expanded=True) as status:
            # --- STEP 1: SORTING THE PDF ---
            reader = PdfReader(uploaded_file)
            page_map = []
            precinct_pattern = re.compile(r'(\d{3})\b')

            for i, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                match = precinct_pattern.search(text)
                if match:
                    page_map.append({'page_obj': page, 'precinct': int(match.group(1))})
            
            # Sort by precinct number
            sorted_map = sorted(page_map, key=lambda x: x['precinct'])
            
            # Create Sorted PDF in memory
            writer = PdfWriter()
            for item in sorted_map:
                writer.add_page(item['page_obj'])
            
            sorted_pdf_buffer = io.BytesIO()
            writer.write(sorted_pdf_buffer)
            sorted_pdf_bytes = sorted_pdf_buffer.getvalue()

            # --- STEP 2: EXTRACTION (USING SORTED LOGIC) ---
            full_data, audit_data = [], []
            row_pattern = re.compile(r'((?:\d+[\d,.]*\s*){4,12})$')

            # Use pdfplumber on the bytes we just created
            with pdfplumber.open(io.BytesIO(sorted_pdf_bytes)) as pdf:
                for i, page in enumerate(pdf.pages):
                    text = page.extract_text()
                    if not text: continue
                    
                    # Page-based Precinct Logic (Skip 76)
                    base_num = i + 1
                    if base_num >= 76: base_num += 1
                    precinct_id = str(base_num).zfill(3)
                    
                    lines = text.split('\n')
                    current_race, rep_row_count = None, 0
                    found_under, found_over = False, False

                    for line in lines:
                        line = line.strip()
                        if "United States Senator" in line:
                            current_race, found_under, found_over, rep_row_count = "US Senator", False, False, 0
                        elif "United States Representative" in line:
                            current_race = "US Representative"
                            found_under, found_over, rep_row_count = False, False, 0

                        if current_race:
                            match = row_pattern.search(line)
                            if match:
                                data_str = match.group(1)
                                label = line.replace(data_str, "").strip()
                                if any(x in label for x in ["Choice", "Party", "Page"]): continue
                                data_points = data_str.split()
                                
                                # Full Report Logic
                                if current_race == "US Senator" or (current_race == "US Representative" and rep_row_count < 5):
                                    full_data.append([precinct_id, current_race, label] + data_points)
                                    if current_race == "US Representative": rep_row_count += 1
                                
                                # Audit Report Logic
                                if "Undervotes" in label and not found_under:
                                    audit_data.append([precinct_id, current_race, "Undervotes"] + data_points[:4])
                                    found_under = True
                                elif "Overvotes" in label and not found_over:
                                    audit_data.append([precinct_id, current_race, "Overvotes"] + data_points[:4])
                                    found_over = True

            # Helper to convert DF to Excel
            def to_excel(df, cols=None):
                output = io.BytesIO()
                with pd.ExcelWriter(output, engine='openpyxl') as wr:
                    if cols: df.columns = cols[:len(df.columns)]
                    df.to_excel(wr, index=False)
                return output.getvalue()

            full_cols = ["Precinct", "Race", "Label", "Abs", "Abs%", "Early", "Early%", "EDay", "EDay%", "Total", "Total%"]
            audit_cols = ["Precinct", "Race", "Label", "Abs", "Early", "EDay", "Total"]

            full_xlsx = to_excel(pd.DataFrame(full_data), full_cols)
            audit_xlsx = to_excel(pd.DataFrame(audit_data), audit_cols)

            status.update(label="All files ready!", state="complete")

        # --- DOWNLOAD BUTTONS ---
        st.divider()
        st.download_button("📂 Download Sorted PDF", sorted_pdf_bytes, "Sorted_Precincts.pdf", "application/pdf")
        col1, col2 = st.columns(2)
        col1.download_button("📊 Full Report (Excel)", full_xlsx, "Full_Report.xlsx")
        col2.download_button("📉 Audit Report (Excel)", audit_xlsx, "Audit_Report.xlsx")