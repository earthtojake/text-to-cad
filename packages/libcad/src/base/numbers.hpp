// numbers.hpp: every number the core reads from text or writes as text, in the C locale whatever locale the host
// process set. strtod, atof and printf's %f %e %g read and write the decimal point of the process's LC_NUMERIC, so
// under a decimal-comma locale (de_DE) "1.5" reads as 1 and 1.5 prints "1,5": every .xbf's JSON and STEP's would be
// refused and every export's numbers written wrong. Nothing in cad sets a locale, but a host process may. Each
// platform's path, and why it is exact (it is the C library's or the C++ library's own conversion, in the C locale):
//
//   reading (strtod_c: strtod's grammar and its correctly rounded result, as in the C locale)
//     WebAssembly (Emscripten's musl)  strtod: musl's has no locale's decimal point to read
//     Linux (glibc)                    strtod_l with newlocale(LC_ALL_MASK, "C"): glibc's strtod itself, its locale given
//     macOS (Apple's libc)             strtod_l with newlocale(LC_ALL_MASK, "C") (<xlocale.h>), likewise
//     Windows (MinGW-w64, UCRT)        _strtod_l with _create_locale(LC_ALL, "C"): the UCRT's strtod, its locale given
//   writing (printed: printf's %.*f, %.*e, %.*g of one double, as in the C locale)
//     every platform but Apple         std::to_chars with a format and a precision, which the standard defines as
//                                      printf's conversion in the C locale (libstdc++ from GCC 11, libc++), and which
//                                      reads no locale at all
//     macOS                            snprintf_l with the C locale (<xlocale.h>): Apple's libc++ has the double's
//                                      std::to_chars from macOS 13.3 only, and the deployment target is 11.0
//
// No other place in the core may call strtod, atof, sscanf, the printf family on a floating-point number, std::stod
// or a stream's << of one; integers' text (std::to_string, atoi, strtol, printf's %d and %x) reads no decimal point.
#pragma once

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <string>

#if defined(__EMSCRIPTEN__) || defined(__wasm__)
#define CAD_NUMBERS_MUSL
#include <charconv>
#elif defined(__APPLE__)
#define CAD_NUMBERS_APPLE
#include <locale.h>
#include <xlocale.h>
#elif defined(_WIN32)
#define CAD_NUMBERS_WINDOWS
#include <charconv>
#include <locale.h>
#elif defined(__GLIBC__)
#define CAD_NUMBERS_GLIBC
#include <charconv>
#include <locale.h>
#else
#error "numbers.hpp: no strtod in the C locale is known for this platform; add its path above"
#endif

namespace cad {

namespace detail {
#if defined(CAD_NUMBERS_APPLE) || defined(CAD_NUMBERS_GLIBC)
// The C locale, made once (a function's static: made by the first caller, safely across threads) and kept.
inline locale_t c_locale() {
  static const locale_t made = newlocale(LC_ALL_MASK, "C", (locale_t)0);
  return made;
}
#elif defined(CAD_NUMBERS_WINDOWS)
inline _locale_t c_locale() {
  static const _locale_t made = _create_locale(LC_ALL, "C");
  return made;
}
#endif
}  // namespace detail

// strtod in the C locale: the same grammar (leading white space, a sign, decimal or hexadecimal, inf and nan), the same
// correctly rounded double, and `end` set as strtod sets it.
inline double strtod_c(const char* text, char** end) {
#if defined(CAD_NUMBERS_MUSL)
  return std::strtod(text, end);
#elif defined(CAD_NUMBERS_WINDOWS)
  return _strtod_l(text, end, detail::c_locale());
#else
  return strtod_l(text, end, detail::c_locale());
#endif
}

// atof in the C locale.
inline double atof_c(const char* text) { return strtod_c(text, nullptr); }

// printf's "%.*<conversion>" of one double in the C locale: conversion 'f', 'e' or 'g', precision at most 40.
inline std::string printed(double value, char conversion, int precision) {
  char buf[400];
#if defined(CAD_NUMBERS_APPLE)
  const char format[] = {'%', '.', '*', conversion, '\0'};
  const int n = snprintf_l(buf, sizeof buf, detail::c_locale(), format, precision, value);
  return std::string(buf, n > 0 ? std::min<size_t>(size_t(n), sizeof buf - 1) : 0);
#else
  const std::chars_format format = conversion == 'f'   ? std::chars_format::fixed
                                   : conversion == 'e' ? std::chars_format::scientific
                                                       : std::chars_format::general;
  const auto done = std::to_chars(buf, buf + sizeof buf, value, format, precision);
  return std::string(buf, done.ptr);
#endif
}

// Python's round(value, places): the correctly rounded decimal of `places` places, read back.
inline double round_places(double value, int places) { return strtod_c(printed(value, 'f', places).c_str(), nullptr); }

}  // namespace cad
