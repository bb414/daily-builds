"""Small bank downloads made up for the tests, each awkward in one way: a QIF
with month-first dates, a semicolon CSV with quotes, decimal commas and a
total line, a Windows-1252 CSV with a pound sign, a UTF-16 TSV with a byte
order mark, a CSV with no usable headings, and an OFX for a bank account."""

import codecs
import os

FILES = {
    'month-first.qif': ("!Type:Bank\r\nD12/25'26\r\nT-12.50\r\nPCORNER SHOP\r\n^\r\nD01/03'27\r\nT1,100.00\r\nPWAGES\r\n"
                        "MREF 1\r\nNSO\r\n^\r\nD01/14'27\r\nU-3.20\r\nPBUS\r\n^\r\n").encode('ascii'),
    'semicolon.csv': ('Datum;Popis;\u010c\u00e1stka;Z\u016fstatek\r\n'
                      '"01.09.2026";"Mzda; z\u00e1\u0159\u00ed";"28.500,00";"46.930,50"\r\n'
                      '"02.09.2026";"N\u00e1jem ""byt""";"-14.500,00";"32.430,50"\r\n'
                      '"05.09.2026";"Potraviny";"-1.234,56";"31.195,94"\r\n'
                      ';"Celkem";"12.765,44";\r\n').encode('utf-8'),
    'windows.csv': (b'Date,Description,Amount\r\n01/10/2026,Caf\xe9 \xa3 latte,-3.50\r\n'
                    b'02/10/2026,Refund \x80 travel,12.00\r\n'),
    'utf16.tsv': codecs.BOM_UTF16_LE + ('Date\tDetails\tPaid out\tPaid in\tBalance\r\n'
                                        '03/11/2026\tRENT\t500.00\t\t1,500.00\r\n'
                                        '04/11/2026\tPAY\t\t2,000.00\t3,500.00\r\n').encode('utf-16-le'),
    'no-headings.csv': b'Foo,Bar\n1,2\n3,4\n',
    'bank.ofx': (b'OFXHEADER:100\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>gbp<BANKACCTFROM><BANKID>090126'
                 b'<ACCTID>31415926<ACCTTYPE>SAVINGS</BANKACCTFROM>\n<BANKTRANLIST><DTSTART>20261101<DTEND>20261130\n'
                 b'<STMTTRN><DTPOSTED>20261105<TRNAMT>12,50<NAME>A &amp; B<MEMO>x</STMTTRN>\n'
                 b'<STMTTRN><DTPOSTED>20261103<TRNAMT>-2.00<NAME>C</STMTTRN>\n'
                 b'<STMTTRN><DTPOSTED>bad<TRNAMT>1.00</STMTTRN>\n</BANKTRANLIST><LEDGERBAL><BALAMT>110.50<DTASOF>'
                 b'20261130</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>\n'),
}


def write_all(folder):
    """Writes every made-up download into folder; returns their paths."""
    out = []
    for name, data in FILES.items():
        p = os.path.join(folder, name)
        with open(p, 'wb') as fh:
            fh.write(data)
        out.append(p)
    return out
