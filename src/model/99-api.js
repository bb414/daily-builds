// ---------------------------------------------------------------------------

return {
  version: '1.0.0',
  readFile, sniff, readMbox, readMsg, readTnef, tnefToMessage, readEmlx, readCfb, MboxScanner, mboxMessageBytes,
  messageFromMime, parseEntity, parseHeaderText, decodeWords, parseParams, parseAddressList, parseDate, localParts, rfc2822Date,
  decodeText, base64Decode, base64Encode, qpDecode, qpEncode, crc32, rtfCrc, sha256, Sha256, decompressRtf, rtfConvert,
  sanitiseHtml, htmlToText, textToHtml, frameDoc, cidMap, listZip, zipEndInfo, zip64EndInfo, centralDirectory, localDataStart, ZipWriter, zipEntryData, writeZip, inflateRaw,
  visibleAttachments, lightCopy, attachmentSha, messageKey, summarise, findDuplicates, folderNames, folderList, folderPath, isLeftOut, normaliseSubject, conversationSubject, threadKeys, quotedSplit, conversations, groupKeys, fingerprint, displayDate, formatAddress,
  exportEml, exportMbox, emlFileName, safeName, planAttachments, csvIndex, recordHtml, recordDocument, archiveHtml, archiveRow, archiveDocument,
  checksumText, parseChecksums, compareChecksums, CHECKSUMS, humanSize, utf8Bytes, latin1, concat, NOTE_TEXT, FILE_ERRORS, SCHEMES, FormatError,
};
