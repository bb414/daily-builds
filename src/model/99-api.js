// ---------------------------------------------------------------------------

return {
  version: '1.0.0',
  readFile, sniff, readMbox, readMsg, readTnef, tnefToMessage, readEmlx, readCfb, MboxScanner, mboxMessageBytes,
  messageFromMime, parseEntity, parseHeaderText, decodeWords, parseParams, parseAddressList, parseDate, localParts, rfc2822Date,
  decodeText, base64Decode, base64Encode, qpDecode, qpEncode, crc32, rtfCrc, sha256, decompressRtf, rtfConvert,
  sanitiseHtml, htmlToText, textToHtml, frameDoc, cidMap, listZip, zipEntryData, writeZip, inflateRaw,
  visibleAttachments, attachmentSha, messageKey, summarise, findDuplicates, groupKeys, fingerprint, displayDate, formatAddress,
  exportEml, exportMbox, emlFileName, safeName, planAttachments, csvIndex, recordHtml, recordDocument, archiveHtml,
  humanSize, utf8Bytes, latin1, concat, NOTE_TEXT, FILE_ERRORS, SCHEMES, FormatError,
};
