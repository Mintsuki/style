"""Which standard headers declare which names: for include-what-you-use,
and for the names that a header which is itself a standard header takes as
the standard spells them. The C standard's Annex B, of C11 and of C23, gives
those of the freestanding headers, and C23's 7.18.1 the types that
<stdbit.h> makes available, which Annex B leaves out."""

_WIDTHS = ("8", "16", "32", "64")


def _for_widths(forms):
    """The names of each form, '{N}' standing for the widths that every
    implementation has."""
    return " ".join(form.replace("{N}", width) for form in forms.split() for width in _WIDTHS)


def _with_float_forms(functions):
    """The functions of <math.h> with their float and long double forms,
    such as sqrt, sqrtf, and sqrtl."""
    return " ".join(f"{f} {f}f {f}l" for f in functions.split())


_TABLE = {
    "stddef.h": (
        "size_t ptrdiff_t NULL offsetof max_align_t wchar_t nullptr_t unreachable "
        "__STDC_VERSION_STDDEF_H__"
    ),
    "stdint.h": (
        _for_widths("int{N}_t uint{N}_t int_least{N}_t uint_least{N}_t int_fast{N}_t uint_fast{N}_t "
                    "INT{N}_MIN INT{N}_MAX INT{N}_WIDTH UINT{N}_MAX UINT{N}_WIDTH INT_LEAST{N}_MIN "
                    "INT_LEAST{N}_MAX INT_LEAST{N}_WIDTH UINT_LEAST{N}_MAX UINT_LEAST{N}_WIDTH "
                    "INT_FAST{N}_MIN INT_FAST{N}_MAX INT_FAST{N}_WIDTH UINT_FAST{N}_MAX "
                    "UINT_FAST{N}_WIDTH INT{N}_C UINT{N}_C")
        + " intptr_t uintptr_t intmax_t uintmax_t INTPTR_MIN INTPTR_MAX INTPTR_WIDTH UINTPTR_MAX "
        "UINTPTR_WIDTH INTMAX_MIN INTMAX_MAX INTMAX_WIDTH UINTMAX_MAX UINTMAX_WIDTH SIZE_MAX "
        "SIZE_WIDTH PTRDIFF_MIN PTRDIFF_MAX PTRDIFF_WIDTH SIG_ATOMIC_MIN SIG_ATOMIC_MAX "
        "SIG_ATOMIC_WIDTH WCHAR_MIN WCHAR_MAX WCHAR_WIDTH WINT_MIN WINT_MAX WINT_WIDTH INTMAX_C "
        "UINTMAX_C __STDC_VERSION_STDINT_H__"
    ),
    "stdbool.h": "bool true false __bool_true_false_are_defined",
    "stdarg.h": "va_list va_start va_end va_arg va_copy __STDC_VERSION_STDARG_H__",
    "limits.h": (
        "CHAR_BIT SCHAR_MIN SCHAR_MAX UCHAR_MAX CHAR_MIN CHAR_MAX SHRT_MIN SHRT_MAX USHRT_MAX "
        "INT_MIN INT_MAX UINT_MAX LONG_MIN LONG_MAX ULONG_MAX LLONG_MIN LLONG_MAX ULLONG_MAX "
        "MB_LEN_MAX BOOL_MAX BOOL_WIDTH CHAR_WIDTH SCHAR_WIDTH UCHAR_WIDTH SHRT_WIDTH "
        "USHRT_WIDTH INT_WIDTH UINT_WIDTH LONG_WIDTH ULONG_WIDTH LLONG_WIDTH ULLONG_WIDTH "
        "BITINT_MAXWIDTH __STDC_VERSION_LIMITS_H__"
    ),
    "stdalign.h": "alignas alignof __alignas_is_defined __alignof_is_defined",
    "stdnoreturn.h": "noreturn",
    "iso646.h": "and and_eq bitand bitor compl not not_eq or or_eq xor xor_eq",
    "stdatomic.h": (
        "atomic_flag atomic_bool atomic_char atomic_schar atomic_uchar atomic_short "
        "atomic_ushort atomic_int atomic_uint atomic_long atomic_ulong atomic_llong "
        "atomic_ullong atomic_char8_t atomic_char16_t atomic_char32_t atomic_wchar_t "
        + _for_widths("atomic_int_least{N}_t atomic_uint_least{N}_t atomic_int_fast{N}_t "
                      "atomic_uint_fast{N}_t")
        + " atomic_intptr_t atomic_uintptr_t atomic_size_t atomic_ptrdiff_t atomic_intmax_t "
        "atomic_uintmax_t memory_order memory_order_relaxed memory_order_consume "
        "memory_order_acquire memory_order_release memory_order_acq_rel memory_order_seq_cst "
        "atomic_load atomic_store atomic_exchange atomic_load_explicit atomic_store_explicit "
        "atomic_exchange_explicit "
        + " ".join(f"atomic_fetch_{key} atomic_fetch_{key}_explicit"
                   for key in ("add", "sub", "or", "xor", "and"))
        + " atomic_compare_exchange_strong atomic_compare_exchange_weak "
        "atomic_compare_exchange_strong_explicit atomic_compare_exchange_weak_explicit "
        "atomic_thread_fence atomic_signal_fence atomic_flag_test_and_set atomic_flag_clear "
        "atomic_flag_test_and_set_explicit atomic_flag_clear_explicit atomic_init "
        "ATOMIC_FLAG_INIT ATOMIC_VAR_INIT kill_dependency atomic_is_lock_free "
        "ATOMIC_BOOL_LOCK_FREE ATOMIC_CHAR_LOCK_FREE ATOMIC_CHAR8_T_LOCK_FREE "
        "ATOMIC_CHAR16_T_LOCK_FREE ATOMIC_CHAR32_T_LOCK_FREE ATOMIC_WCHAR_T_LOCK_FREE "
        "ATOMIC_SHORT_LOCK_FREE ATOMIC_INT_LOCK_FREE ATOMIC_LONG_LOCK_FREE "
        "ATOMIC_LLONG_LOCK_FREE ATOMIC_POINTER_LOCK_FREE __STDC_VERSION_STDATOMIC_H__"
    ),
    "string.h": (
        "memcpy memmove memset memcmp memchr memccpy memset_explicit strlen strcmp strncmp "
        "strcpy strncpy strcat strncat strchr strrchr strstr strtok strerror strspn strcspn "
        "strpbrk strcoll strxfrm strdup strndup size_t NULL"
    ),
    "stdlib.h": (
        "malloc calloc realloc free aligned_alloc abort exit _Exit quick_exit atexit "
        "at_quick_exit qsort bsearch abs labs llabs div ldiv lldiv strtol strtoul strtoll "
        "strtoull strtod strtof strtold atoi atol atoll atof getenv system rand srand "
        "EXIT_SUCCESS EXIT_FAILURE RAND_MAX MB_CUR_MAX size_t NULL wchar_t div_t ldiv_t lldiv_t"
    ),
    "stdio.h": (
        "printf fprintf sprintf snprintf vprintf vfprintf vsprintf vsnprintf scanf fscanf "
        "sscanf puts fputs putchar fputc putc getchar fgetc getc fgets fopen fclose fflush "
        "fread fwrite fseek ftell rewind remove rename perror setvbuf FILE fpos_t stdin "
        "stdout stderr EOF BUFSIZ SEEK_SET SEEK_CUR SEEK_END size_t NULL"
    ),
    "inttypes.h": (
        "PRId8 PRId16 PRId32 PRId64 PRIi8 PRIi16 PRIi32 PRIi64 PRIu8 PRIu16 PRIu32 PRIu64 "
        "PRIx8 PRIx16 PRIx32 PRIx64 PRIX8 PRIX16 PRIX32 PRIX64 PRIo8 PRIo16 PRIo32 PRIo64 "
        "PRIdMAX PRIuMAX PRIxMAX PRIdPTR PRIuPTR PRIxPTR SCNd32 SCNu32 SCNx32 SCNd64 SCNu64 "
        "SCNx64 imaxdiv_t imaxabs imaxdiv strtoimax strtoumax"
    ),
    "float.h": (
        "FLT_RADIX FLT_MANT_DIG DBL_MANT_DIG LDBL_MANT_DIG FLT_DIG DBL_DIG LDBL_DIG FLT_MIN "
        "DBL_MIN LDBL_MIN FLT_MAX DBL_MAX LDBL_MAX FLT_EPSILON DBL_EPSILON LDBL_EPSILON "
        "FLT_MIN_EXP DBL_MIN_EXP LDBL_MIN_EXP FLT_MAX_EXP DBL_MAX_EXP LDBL_MAX_EXP "
        "FLT_MIN_10_EXP DBL_MIN_10_EXP LDBL_MIN_10_EXP FLT_MAX_10_EXP DBL_MAX_10_EXP "
        "LDBL_MAX_10_EXP FLT_ROUNDS FLT_EVAL_METHOD DECIMAL_DIG FLT_DECIMAL_DIG DBL_DECIMAL_DIG "
        "LDBL_DECIMAL_DIG FLT_HAS_SUBNORM DBL_HAS_SUBNORM LDBL_HAS_SUBNORM FLT_TRUE_MIN "
        "DBL_TRUE_MIN LDBL_TRUE_MIN FLT_IS_IEC_60559 DBL_IS_IEC_60559 LDBL_IS_IEC_60559 "
        "FLT_NORM_MAX DBL_NORM_MAX LDBL_NORM_MAX FLT_SNAN DBL_SNAN LDBL_SNAN INFINITY NAN "
        "__STDC_VERSION_FLOAT_H__"
    ),
    "assert.h": "assert static_assert",
    "errno.h": "errno EDOM ERANGE EILSEQ",
    "ctype.h": (
        "isalnum isalpha isblank iscntrl isdigit isgraph islower isprint ispunct isspace "
        "isupper isxdigit tolower toupper"
    ),
    "stdbit.h": (
        " ".join(f"stdc_{op} " + " ".join(f"stdc_{op}_{suffix}"
                                          for suffix in ("uc", "us", "ui", "ul", "ull"))
                 for op in ("leading_zeros", "leading_ones", "trailing_zeros", "trailing_ones",
                            "first_leading_zero", "first_leading_one", "first_trailing_zero",
                            "first_trailing_one", "count_zeros", "count_ones", "has_single_bit",
                            "bit_width", "bit_floor", "bit_ceil"))
        + " __STDC_ENDIAN_LITTLE__ __STDC_ENDIAN_BIG__ __STDC_ENDIAN_NATIVE__ "
        "__STDC_VERSION_STDBIT_H__"
    ),
    "stdckdint.h": "ckd_add ckd_sub ckd_mul __STDC_VERSION_STDCKDINT_H__",
    "setjmp.h": "jmp_buf setjmp longjmp",
    "signal.h": "sig_atomic_t signal raise SIGABRT SIGFPE SIGILL SIGINT SIGSEGV SIGTERM",
    "time.h": "time_t clock_t time clock difftime mktime strftime gmtime localtime CLOCKS_PER_SEC",
    "wchar.h": "wchar_t wint_t mbstate_t WEOF",
    "uchar.h": "char16_t char32_t char8_t",
    "math.h": (
        "float_t double_t HUGE_VAL HUGE_VALF HUGE_VALL INFINITY NAN FP_INFINITE FP_NAN "
        "FP_NORMAL FP_SUBNORMAL FP_ZERO FP_FAST_FMA FP_FAST_FMAF FP_FAST_FMAL FP_ILOGB0 "
        "FP_ILOGBNAN MATH_ERRNO MATH_ERREXCEPT math_errhandling fpclassify isfinite isinf isnan "
        "isnormal signbit isgreater isgreaterequal isless islessequal islessgreater isunordered "
        + _with_float_forms(
            "acos asin atan atan2 cos sin tan acosh asinh atanh cosh sinh tanh exp exp2 expm1 "
            "frexp ilogb ldexp log log10 log1p log2 logb modf scalbn scalbln cbrt fabs hypot pow "
            "sqrt erf erfc lgamma tgamma ceil floor nearbyint rint lrint llrint round lround "
            "llround trunc fmod remainder remquo copysign nan nextafter nexttoward fdim fmax fmin "
            "fma"
        )
    ),
}

# The names that a header makes available beside its own, which another
# header is the own of: C23's 7.18.1 has <stdbit.h> make size_t and the exact-
# and least-width types of <stdint.h> available.
_ALSO = {
    "stdbit.h": "size_t " + _for_widths("int{N}_t uint{N}_t int_least{N}_t uint_least{N}_t"),
}

STANDARD_HEADERS = frozenset(_TABLE)
HEADERS_OF = {}
for _header, _names in _TABLE.items():
    for _name in _names.split():
        HEADERS_OF.setdefault(_name, set()).add(_header)
# The headers that the standard declares each name in, before the ones that
# serve only by including them.
OWN_HEADERS_OF = {name: frozenset(headers) for name, headers in HEADERS_OF.items()}
# inttypes.h includes stdint.h by the standard, so names from either serve.
for _name, _headers in HEADERS_OF.items():
    if "stdint.h" in _headers:
        _headers.add("inttypes.h")
# A header that makes a name available serves for it too.
for _header, _names in _ALSO.items():
    for _name in _names.split():
        HEADERS_OF.setdefault(_name, set()).add(_header)


def names_of(header):
    """The names that the standard gives a header, those it makes available
    included."""
    return frozenset(_TABLE.get(header, "").split() + _ALSO.get(header, "").split())


def headers_of(name):
    return HEADERS_OF.get(name)


def preferred_header(name):
    """The header to name for a standard name: one that the standard declares
    it in, rather than one that only includes that."""
    return sorted(OWN_HEADERS_OF.get(name) or HEADERS_OF[name])[0]
