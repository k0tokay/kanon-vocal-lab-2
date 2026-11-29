// Formants and the input impedance seen from the glottis, per vowel of a speaker.
//   tract_imp speaker.speaker a i u ...
// For each vowel: F1-F4 (Hz) and |Z|, phase of the input impedance at the first pharynx section
// from 100 to 1200 Hz in 25 Hz steps (positive phase = inertive, negative = compliant).
#include "VocalTractLabApi.cpp"
#include <cstdio>

int main(int argc, char **argv)
{
  if (argc < 3 || vtlInitialize(argv[1]) != 0) { return 1; }
  const int N = 4096;     // spectrum length: bins of FS / N Hz
  for (int a = 2; a < argc; a++)
  {
    int si = vocalTract->getShapeIndex(argv[a]);
    if (si < 0) { continue; }
    for (int k = 0; k < VocalTract::NUM_PARAMS; k++) { vocalTract->params[k].x = vocalTract->shapes[si].param[k]; }
    vocalTract->calculateAll();
    TlModel *tlp = new TlModel();     // large: not on the stack
    TlModel &tl = *tlp;
    vocalTract->getTube(&tl.tube);
    tl.tube.resetGlottisSections(0.0);
    double ff[8], bw[8];
    int nf = 0;
    bool fric, clos, nas;
    tl.getFormants(ff, bw, nf, 8, fric, clos, nas);
    printf("%s formants", argv[a]);
    for (int k = 0; k < std::min(nf, 4); k++) { printf(" %.0f", ff[k]); }
    printf("\n");
    ComplexSignal z(N);
    tl.getSpectrum(TlModel::INPUT_IMPEDANCE, &z, N, Tube::FIRST_PHARYNX_SECTION);
    double df = (double)AUDIO_SAMPLING_RATE_HZ / N;
    for (double f = 100; f <= 1200; f += 25)
    {
      int b = (int)lround(f / df);
      double re = z.re[b], im = z.im[b];
      printf("  %5.0f |Z| %8.1f phase %+6.1f\n", f, sqrt(re*re + im*im), atan2(im, re)*180.0 / M_PI);
    }
    delete tlp;
  }
  return 0;
}
