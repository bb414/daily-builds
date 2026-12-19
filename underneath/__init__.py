"""Nothing underneath, the Python companion.

Redacts PDFs, Word documents and Excel workbooks on this computer so the
redacted words are really gone, strips what files hide, proves the result by
reading it back, and checks documents other people redacted. It follows the
browser app in app/ exactly: the finders, rules files and the Word and Excel
pipelines are ports of the app's model and give the same results.

    python -m underneath redact statement.pdf --purpose landlord
    python -m underneath check someone-elses.pdf --html report.html
"""

__version__ = '1.0.0'
