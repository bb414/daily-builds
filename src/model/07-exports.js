// ---------------------------------------------------------------------------
// The public face of the model.
// ---------------------------------------------------------------------------

const TravelLight = {
  version: '1.0.0',
  // bytes
  toBytes, utf8, encodeUtf8, crc32, inflateRaw, zlibInflate, concatBytes,
  // reading
  sniff, extOf, baseName, parseJpeg, parsePng, parseWebp, parseGif, parseHeif, parseTiff, parseXmp,
  parseIptc, iccName, estimateQuality, rawPreview, analyseFile, hiddenByGroup, humanBytes, plainDate, isoDate,
  // batch
  GROUPS, DEFAULT_POLICY, haversine, clusterPlaces, sharedSerials, batchSummary,
  // writing
  buildTiff, exifApp1, exifSpecFromFields, keptExifSpec, stripBytes, verifyOutput, pngChunk,
  // planning
  dhash, hamming, sharpness, LOOKALIKE_BITS, lookAlikeGroups, sharpestOf,
  PRESETS, ASPECTS, aspectId, bestCropFocus, formatFits, resolvePreset, limitToBytes, planSize, classifyPixels, chooseFormat, fitToBytes,
  safeName, planNames, OUT_EXT, EMAIL_MB, WHOLE_MODES, ZIP_ENTRY_BYTES, shareBudget, splitParts,
  // outputs
  makeZip, toCsv, reportRows, settingsToJson, settingsFromJson,
  // samples
  mulberry32, buildXmp, fakeMp4, assembleJpeg, assemblePng, assembleWebp, minimalPdf, sampleRecipes, finishSample
};

if (typeof module !== 'undefined' && module.exports) module.exports = TravelLight;
root.TravelLight = TravelLight;
