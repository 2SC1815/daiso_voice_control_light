/* コンパイラが、配列の初期化やコピーのために自動で呼び出す関数。標準ライブラリを使わないので、ここで用意する */
#include <stddef.h>

__attribute__((no_builtin)) void *memset(void *dst, int value, size_t n) {
    for (unsigned char *d = dst; n; n--) *d++ = (unsigned char)value;
    return dst;
}
__attribute__((no_builtin)) void *memcpy(void *restrict dst, const void *restrict src, size_t n) {
    const unsigned char *s = src;
    for (unsigned char *d = dst; n; n--) *d++ = *s++;
    return dst;
}
__attribute__((no_builtin)) void *memmove(void *dst, const void *src, size_t n) {
    unsigned char *d = dst;
    const unsigned char *s = src;
    if (d <= s) for (; n; n--) *d++ = *s++;
    else while (n--) d[n] = s[n];
    return dst;
}
