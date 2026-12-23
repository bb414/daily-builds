return {
  version: '1.0.0',
  // bytes, text, zip
  utf8, fromUtf8, fromCp1252, decodeText, b64encode, b64decode, crc32, inflateRaw, deflateRaw, readZip, writeZip, zipGet,
  // xml
  parseXml, serializeXml, findAll, attr, textOf,
  // lists
  csvRows, sniffDelimiter, readListFile, buildList, pickSheet, tidyPeople, roleColumns, titleCaseName, cleanEmail, validEmail,
  isTestName, columnKind, colLetter, loadList, makeRun, applyEdits, readLog, matchFiles, today, hasSource, userError,
  // values and fields
  parseDate, formatDate, parseNumber, formatNumber, formatValue, parseTypedField, fieldKey, matchScore, matchFields,
  resolveValue, personValue, sumColumn, groupChoices, firstWord, lastWord, initials, applyCase, ordinal,
  // templates
  readDocxTemplate, scanFields, mergeDocx, mergeDocxParts, combineDocx, docxParagraphs, partText, labelsPerSheet, readPptxTemplate, mergePptx, mergeSlide, combinePptx, pptxParagraphs, partRels,
  readEmailTemplate, renderEmail, fillText, buildEml, parseMime, parseAddressList, qpEncode, encodeWord, escHtml,
  fontMetrics, helveticaMetrics, layoutText, textWidth, missingChars,
  // the run
  templateLabel, fieldsOf, planRun, mergeContext, entryContext, docxForEntry, combinedDocx, emailFor, leftovers,
  fileNameFor, fileSafe, checkPdfFits, placeLines, boxText, formValues, fontLabel, mergeLogCsv, tidiedListCsv, toCsv, projectJson, readProject, defaultSettings, valueContext, fileExt,
};
