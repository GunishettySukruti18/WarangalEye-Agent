WarangalEye Agent - MediVision doctor roster update

Files:
- extractor.py: complete extractor with strict MediVision /doctors/ parsing.
- db.py: complete database module with /doctors added to MediVision's
  official-source allowlist.

Important:
1. Back up your local agents/extractor.py and database/db.py before replacing.
2. Copy extractor.py to agents/extractor.py.
3. Copy db.py to database/db.py.
4. Run only syntax checks first:
   python -m py_compile agents/extractor.py database/db.py
5. Do not run the full workflow until isolated extraction and roster tests pass.

MediVision behavior:
- Only the three doctors explicitly marked "Based at: Warangal" in the
  official doctors directory are extracted.
- The parser bounds each doctor's text at the next doctor heading.
- The source URL must be the official medivisioneyecare.com /doctors/ path.
- Database roster validation accepts that exact official path.
- Existing database records are not modified by replacing these code files.
