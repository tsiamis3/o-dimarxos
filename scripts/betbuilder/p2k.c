/* poisson2k, πυρήνας σε C (ίδιοι κανόνες με το poisson2k.py): 1.000.000 ματς σε λίγα δευτερόλεπτα.
   gcc -O3 -march=native -ffast-math -fopenmp -shared -fPIC p2k.c -o p2k.so -lm */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define MP 12
#define NS 4                                    /* πόντοι, ριμπάουντ, ασίστ, τρίποντα */
#define KB 80                                   /* κουτάκια ανά στατιστικό παίκτη */
#define KT 400
typedef struct { uint64_t s[4]; } R;
static inline uint64_t rl(uint64_t x, int k) { return (x << k) | (x >> (64 - k)); }
static inline uint64_t nx(R *r) { uint64_t *s = r->s, a = rl(s[1] * 5, 7) * 9, t = s[1] << 17;
  s[2] ^= s[0]; s[3] ^= s[1]; s[1] ^= s[2]; s[0] ^= s[3]; s[2] ^= t; s[3] = rl(s[3], 45); return a; }
static inline double U(R *r) { return (nx(r) >> 11) * 0x1.0p-53; }
static double G(R *r) { return sqrt(-2 * log(1 - U(r))) * cos(6.283185307179586 * U(r)); }
static void seed(R *r, uint64_t x) { for (int i = 0; i < 4; i++) { x += 0x9e3779b97f4a7c15ULL; uint64_t z = x;
  z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL; z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL; r->s[i] = z ^ (z >> 31); } }

/* παίκτες: στήλες att def ast orb drb trip tov p3 fg2 fg3 ft stl pf · n2 n3 nf: σουτ που «έχει δει» η posterior (Bayes) */
enum { ATT, DEF, AST, ORB, DRB, TRIP, TOV, P3, FG2, FG3, FT, STL, PF, N2, N3, NF, NC };
/* λίγκα: pstl ptrip q_ft ptov p_orb p_ast credit poss sd lo hi ot day_sd · ανά ομάδα: d2 d3 orb drb ast home */
enum { L_STL, L_TRIP, L_QFT, L_TOV, L_ORB, L_AST, L_CR, L_MU, L_SD, L_LO, L_HI, L_OT, L_DAY, L_BAY, L_K0, L_K1, L_K2, L_K3, L_K4, NL };
enum { T_D2, T_D3, T_ORB, T_DRB, T_AST, T_HM, NT };
/* κατάσταση ομάδας μέσα στο ματς: βάρη επιλογής και ευστοχία (m εύστοχα στα N) */
typedef struct { int n, bay; double w[5][MP], tot[5], m[3][MP], N[3][MP]; } W;
static inline int pick(const W *w, int k, R *r) { double u = U(r) * w->tot[k]; int i = 0; while (i < w->n - 1 && (u -= w->w[k][i]) >= 0) i++; return i; }
/* Bayes μέσα στο ματς: ό,τι γίνεται ενημερώνει την posterior (κάλπη Pólya) */
static inline void saw(W *w, int k, int i) { if (w->bay) { w->w[k][i] += 1; w->tot[k] += 1; } }
static inline int shot(W *w, int q, int i, double f, R *r) { int y = U(r) < w->m[q][i] / w->N[q][i] * f; if (w->bay) { w->N[q][i] += 1; w->m[q][i] += y; } return y; }

static void poss(const double *A, const double *B, W *wa, W *wb, int xa[MP][NS], int xb[MP][NS],
                 const double *L, const double *ta, const double *tb, R *r) {
  for (int z = 0; z < 12; z++) {
    int i = pick(wa, ATT, r), j = pick(wb, DEF, r), miss = 0;
    const double *a = A + i * NC, *b = B + j * NC;
    double stl = fmin(.5, L[L_STL] * b[STL] * a[TOV] / L[L_TOV]), foul = fmin(.6, L[L_TRIP] / L[L_QFT] * b[PF] * a[TRIP]);
    double k = 1 / (1 + foul * (1 - L[L_QFT])), u = U(r);
    if (u < stl * k) { saw(wa, ATT, i); return; }                             /* κλέψιμο */
    if (u < (stl + foul) * k) {                                               /* φάουλ */
      if (U(r) >= L[L_QFT]) continue;                                         /* χωρίς βολές: συνεχίζει η επίθεση */
      saw(wa, ATT, i);
      int m = shot(wa, 2, i, 1, r); m += shot(wa, 2, i, 1, r);
      xa[i][0] += m;
      if (m == 2 || U(r) >= .5) return;
      miss = 1;
    }
    if (!miss) {
      saw(wa, ATT, i);
      double rest = fmax(.3, 1 - stl - foul * L[L_QFT]);
      if (U(r) < fmax(0, a[TOV] - stl) / rest) return;                        /* λάθος */
      int three = U(r) < a[P3];
      if (shot(wa, three, i, (three ? tb[T_D3] : tb[T_D2]) * ta[T_HM], r)) { /* μπήκε */
        xa[i][0] += 2 + three; xa[i][3] += three;
        if (U(r) < fmin(.9, L[L_AST] * ta[T_AST])) { int q = i; for (int t = 0; t < 20 && q == i; t++) q = pick(wa, AST, r); if (q != i) { xa[q][2]++; saw(wa, AST, q); } }
        return;
      }
    }
    double o = L[L_ORB] * ta[T_ORB], d = (1 - L[L_ORB]) * tb[T_DRB];          /* ζάρι ριμπάουντ */
    int off = U(r) < o / (o + d);
    if (U(r) >= L[L_CR]) return;                                              /* άουτ, ομαδικό */
    if (!off) { int q = pick(wb, DRB, r); xb[q][1]++; saw(wb, DRB, q); return; }
    int q = pick(wa, ORB, r); xa[q][1]++; saw(wa, ORB, q);
  }
}

/* H: [2][MP][NS][KB], S: [2][KT] σκορ, M: [KT] διαφορά+200, T: [KT] σύνολο */
void run(long n, uint64_t sd, const int *np, const double *P, const double *L, const double *T, int64_t *H, int64_t *S, int64_t *M, int64_t *Tt) {
#pragma omp parallel
  {
    int64_t *h = calloc(2 * MP * NS * KB, 8), *s = calloc(2 * KT, 8), *mm = calloc(KT, 8), *tt = calloc(KT, 8);
#pragma omp for schedule(static)
    for (long blk = 0; blk < (n + 999) / 1000; blk++) {
      R r; seed(&r, sd * 1000003ULL + blk);
      for (long g = blk * 1000; g < n && g < (blk + 1) * 1000; g++) {
        W w[2]; int x[2][MP][NS]; memset(x, 0, sizeof x);
        for (int t = 0; t < 2; t++) {
          w[t].n = np[t]; w[t].bay = L[L_BAY] > 0;
          for (int k = 0; k < 5; k++) { w[t].tot[k] = 0; for (int i = 0; i < np[t]; i++) w[t].tot[k] += P[(t * MP + i) * NC + k]; }
          for (int k = 0; k < 5; k++) {
            /* Bayes: Dirichlet με συγκέντρωση K (από τα δεδομένα)· κλασικό: η «μέρα» του παίκτη */
            double z = w[t].bay && k != DEF ? L[L_K0 + k] / w[t].tot[k] : 1; w[t].tot[k] = 0;
            for (int i = 0; i < np[t]; i++) w[t].tot[k] += w[t].w[k][i] = P[(t * MP + i) * NC + k] * z;
          }
          for (int i = 0; i < np[t]; i++) {
            const double *q = P + (t * MP + i) * NC;
            if (!w[t].bay) { double d = exp(L[L_DAY] * G(&r)); for (int k = 0; k < 5; k++) { w[t].tot[k] += w[t].w[k][i] * (d - 1); w[t].w[k][i] *= d; } }
            for (int k = 0; k < 3; k++) { w[t].N[k][i] = q[N2 + k]; w[t].m[k][i] = q[FG2 + k] * q[N2 + k]; }
          }
        }
        int N = (int)lrint(fmin(L[L_HI], fmax(L[L_LO], L[L_MU] + L[L_SD] * G(&r)))), sc[2];
        for (int ot = 0; ot < 6; ot++) {
          for (int k = 0; k < N; k++) for (int a = 0; a < 2; a++)
            poss(P + a * MP * NC, P + (1 - a) * MP * NC, &w[a], &w[1 - a], x[a], x[1 - a], L, T + a * NT, T + (1 - a) * NT, &r);
          for (int t = 0; t < 2; t++) { sc[t] = 0; for (int i = 0; i < np[t]; i++) sc[t] += x[t][i][0]; }
          if (sc[0] != sc[1]) break;
          N = (int)L[L_OT];
        }
        for (int t = 0; t < 2; t++) {
          s[t * KT + (sc[t] < KT ? sc[t] : KT - 1)]++;
          for (int i = 0; i < np[t]; i++) for (int k = 0; k < NS; k++) h[((t * MP + i) * NS + k) * KB + (x[t][i][k] < KB ? x[t][i][k] : KB - 1)]++;
        }
        int d = sc[0] - sc[1] + 200; mm[d < 0 ? 0 : d >= KT ? KT - 1 : d]++;
        int q = sc[0] + sc[1]; tt[q < KT ? q : KT - 1]++;
      }
    }
#pragma omp critical
    { for (long i = 0; i < 2 * MP * NS * KB; i++) H[i] += h[i]; for (int i = 0; i < 2 * KT; i++) S[i] += s[i];
      for (int i = 0; i < KT; i++) { M[i] += mm[i]; Tt[i] += tt[i]; } }
    free(h); free(s); free(mm); free(tt);
  }
}
