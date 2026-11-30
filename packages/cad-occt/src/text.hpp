// text.hpp: text a file holds, as a refusal may carry it. A refusal is one line, bounded, and never carries a control
// character, whatever the file held: a name, a handle or a section's name a refusal quotes is said() first, and every
// refusal the ABI answers is made one_line() last (viewcore.cpp), so no file's text can end a line, move a terminal's
// cursor or run to megabytes in what a host prints.
#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

namespace vc {

namespace detail {

// The code point a UTF-8 sequence at `at` encodes and its length; 0 for a byte that starts no well-formed sequence.
inline size_t utf8_at(const std::string& text, size_t at, uint32_t& code) {
  const unsigned char lead = (unsigned char)text[at];
  size_t length = lead < 0x80 ? 1 : (lead >> 5) == 6 ? 2 : (lead >> 4) == 14 ? 3 : (lead >> 3) == 30 ? 4 : 0;
  if (!length || at + length > text.size()) return 0;
  code = length == 1 ? lead : length == 2 ? (lead & 31) : length == 3 ? (lead & 15) : (lead & 7);
  for (size_t k = 1; k < length; ++k) {
    const unsigned char next = (unsigned char)text[at + k];
    if ((next >> 6) != 2) return 0;
    code = (code << 6) | (next & 63);
  }
  static const uint32_t least[] = {0, 0, 0x80, 0x800, 0x10000};
  if (code < least[length] || code > 0x10FFFF || (code >= 0xD800 && code < 0xE000)) return 0;
  return length;
}

// A character no line shows as itself: C0 and C1 controls, DEL, the line and paragraph separators, and the
// bidirectional controls that reorder what follows them.
inline bool control(uint32_t code) {
  return code < 0x20 || (code >= 0x7F && code < 0xA0) || code == 0x2028 || code == 0x2029 ||
         (code >= 0x200E && code <= 0x200F) || (code >= 0x202A && code <= 0x202E) || (code >= 0x2066 && code <= 0x2069) ||
         code == 0xFEFF;
}

}  // namespace detail

// `text` as one line of at most `most` bytes: each control character (and each byte of no well-formed UTF-8) a '?',
// and a text cut short ending "...", on a character's boundary.
inline std::string one_line(const std::string& text, size_t most = 1024) {
  std::string out;
  for (size_t at = 0; at < text.size();) {
    uint32_t code = 0;
    const size_t length = detail::utf8_at(text, at, code);
    const bool shown = length && !detail::control(code);
    if (out.size() + (shown ? length : 1) > most) {
      out += "...";
      break;
    }
    if (shown) out.append(text, at, length);
    else out += '?';
    at += length ? length : 1;
  }
  return out;
}

// A file's text a refusal names (a part's, a joint's, a layer's, a section's): one_line, and at most `most` bytes.
inline std::string said(const std::string& text, size_t most = 64) { return one_line(text, most); }

}  // namespace vc
