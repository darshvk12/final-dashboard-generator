# Data Cleaning Implementation Plan

## Backend Changes
- [x] Modify upload endpoint in `simple_server.py` to automatically clean data using `clean_and_normalize`
- [x] Store both original and cleaned versions of datasets
- [x] Add endpoint to download cleaned data
- [x] Update generate-visualizations and generate-insights to always use stored cleaned data, not payload content
- [x] Update dataset metadata in `db.json` to include cleaning info

## Frontend Changes
- [ ] Update Analytics page to fetch and use cleaned data for visualizations
- [ ] Add "Download Cleaned Data" button in Analytics page
- [ ] Display cleaning summary/info to user

## Testing
- [ ] Test upload with unclean data
- [ ] Verify visualizations use cleaned data
- [ ] Test download functionality
