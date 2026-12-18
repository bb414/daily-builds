"""The model in one place: everything that parses, decodes, checks, fixes,
syncs and writes subtitles.

This is a port of the JavaScript model in app/index.html (the block between
MODEL START and MODEL END), function for function, with the same results.
Names follow Python habits (read_subtitle_bytes for readSubtitleBytes), but
the dictionaries they return keep the JavaScript keys (formatName,
agreementAfter and so on), so results and project files are interchangeable
between the two versions.
"""

from .checks import (FIX_DEFAULTS, OCR_RULES, PRESETS, PROBLEM_KINDS, RX_AD, best_break, check_cues, cps, fix_cues,
                     hi_remove, ocr_fix, reflow, split_cue)
from .core import (VERSION, clamp, clone_cue, clone_cues, fmt_span, fmt_time, line_lengths, parse_time_input, plain, rng,
                   visible_length)
from .compat import rnd
from .encodings import (CODEPAGES, ENC_LANGS, ENC_ORDER, ENCODING_LABELS, LANG_LETTERS, LANG_NAMES, decode_as,
                        decode_single, decode_utf8, decode_utf16, detect_encoding, encode_text, encode_utf8, fix_mojibake,
                        reverse_table, score_single, unencodable)
from .files import (Downsampler, crc32, downsample_to_8k, inflate_entry, make_zip, project_file, read_project, read_wav, read_zip,
                    wav_frames_to_mono, wav_header, write_wav)
from .formats import (FORMAT_NAMES, STOPWORDS, ass_to_text, clean_lines, decode_entities, detect_format, escape_xml,
                      finish_doc, guess_language, parse_ass, parse_lrc, parse_microdvd, parse_sami, parse_sbv, parse_srt,
                      parse_stl, parse_subviewer, parse_table, parse_transcript, parse_ttml, parse_vtt, read_subtitle_bytes,
                      sniff_binary, tidy_tags, xml_tokens, zip_wanted)
from .sample import (SAMPLE_LINES, messy_srt, sample_audio, sample_cut_cues, sample_czech_cues, sample_english_cues,
                     sample_files, sample_timeline)
from .sync import (BLOCK, FPS_PAIRS, FRAME_MS, SpeechMeter, agreement, apply_linear, apply_parts, biquad, blocks,
                   cross_correlate, describe_parts, describe_ratio, describe_sync, exact_fps, fft, find_sync,
                   find_sync_parts, fps_ratio, is_spoken, presence_frames, reference_activity, speech_activity, spoken_cues,
                   two_point)
from .dual import dual_cues, pair_cues, pairs_csv, prepare_dual, study_sheet, write_dual_ass
from .script import ALIGN_SHAPES, align_runs, cut_sentence, is_rolling, speech_runs, split_script, time_script, unroll
from .writers import OUTPUTS, output_name, write_subtitles

__all__ = ['ALIGN_SHAPES', 'BLOCK', 'CODEPAGES', 'ENCODING_LABELS', 'ENC_LANGS', 'ENC_ORDER', 'FIX_DEFAULTS',
           'FORMAT_NAMES', 'FPS_PAIRS', 'FRAME_MS', 'LANG_LETTERS', 'LANG_NAMES', 'OCR_RULES', 'OUTPUTS', 'PRESETS',
           'PROBLEM_KINDS', 'RX_AD', 'SAMPLE_LINES', 'STOPWORDS', 'VERSION', 'Downsampler', 'SpeechMeter',
           'agreement', 'align_runs', 'apply_linear', 'apply_parts', 'ass_to_text', 'best_break', 'biquad', 'blocks',
           'check_cues', 'clamp', 'clean_lines', 'clone_cue', 'clone_cues', 'cps', 'crc32', 'cross_correlate',
           'cut_sentence', 'decode_as', 'decode_entities', 'decode_single', 'decode_utf16', 'decode_utf8',
           'describe_parts', 'describe_ratio', 'describe_sync', 'detect_encoding', 'detect_format',
           'downsample_to_8k', 'dual_cues', 'encode_text', 'encode_utf8', 'escape_xml', 'exact_fps', 'fft',
           'find_sync', 'find_sync_parts', 'finish_doc', 'fix_cues', 'fix_mojibake', 'fmt_span', 'fmt_time',
           'fps_ratio', 'guess_language', 'hi_remove', 'inflate_entry', 'is_rolling', 'is_spoken', 'line_lengths',
           'make_zip', 'messy_srt', 'ocr_fix', 'output_name', 'pair_cues', 'pairs_csv', 'parse_ass', 'parse_lrc',
           'parse_microdvd', 'parse_sami', 'parse_sbv', 'parse_srt', 'parse_stl', 'parse_subviewer', 'parse_table',
           'parse_time_input', 'parse_transcript', 'parse_ttml', 'parse_vtt', 'plain', 'prepare_dual',
           'presence_frames', 'project_file', 'read_project', 'read_subtitle_bytes', 'read_wav', 'read_zip',
           'reference_activity', 'reflow', 'reverse_table', 'rnd', 'rng', 'sample_audio', 'sample_cut_cues',
           'sample_czech_cues', 'sample_english_cues', 'sample_files', 'sample_timeline', 'score_single',
           'sniff_binary', 'speech_activity', 'speech_runs', 'split_cue', 'split_script', 'spoken_cues',
           'study_sheet', 'tidy_tags', 'time_script', 'two_point', 'unencodable', 'unroll', 'visible_length',
           'wav_frames_to_mono', 'wav_header', 'write_dual_ass', 'write_subtitles', 'write_wav', 'xml_tokens',
           'zip_wanted']
