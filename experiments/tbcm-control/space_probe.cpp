// Steady vowels at fixed glottis control parameters, one point per line, for the search of the
// parameter space (space.py). The speaker is loaded once; no gestural score or files per point.
//   space_probe speaker.speaker [wav_dir seconds] < points > metrics
// With wav_dir, each point's voice is also written as <wav_dir>/<id>.wav (16 bit, the whole
// duration, peak at -1 dBFS); the measures stay those of 0.3-0.5 s.
// Input line:  id vowel f0_Hz pressure_Pa lca ia pca ta
// Output line: id voiced f0 err_st ac_cm3s dcmin_cm3s cq h1h2_dB shr_dB hnr_dB alt_pct level_dB strain
//              cqf drop_dB post_cm2
// cq = share of samples with contact; cqf = share of samples with the flow within 10 % of its
// range above the 1st percentile (as diag.measure); drop = level around F0 minus 2-5 kHz of the
// flow derivative; post = mean posterior glottal area.
// The voice runs 0.5 s (the pressure rises over the first 20 ms); everything is measured in
// 0.3-0.5 s. The other control parameters are those of the speaker's modal shape.
#include "VocalTractLabApi.cpp"
#include <cstdio>
#include <sstream>
#include <complex>

namespace
{
  const int FS = AUDIO_SAMPLING_RATE_HZ;
  const int W0 = (int)(0.3*FS);    // window start
  const int W1 = (int)(0.5*FS);    // window end

  void writeWav(const string &path, const vector<double> &y)
  {
    double peak = 1e-9;
    for (double x : y) { peak = std::max(peak, fabs(x)); }
    double k = 0.891*32767.0 / peak;
    FILE *f = fopen(path.c_str(), "wb");
    if (f == NULL) { return; }
    int n = (int)y.size(), bytes = 2*n, rate = FS, brate = 2*FS, chunk = 36 + bytes;
    short ch = 1, align = 2, bits = 16, fmt = 1;
    int sub = 16;
    fwrite("RIFF", 1, 4, f); fwrite(&chunk, 4, 1, f); fwrite("WAVEfmt ", 1, 8, f);
    fwrite(&sub, 4, 1, f); fwrite(&fmt, 2, 1, f); fwrite(&ch, 2, 1, f); fwrite(&rate, 4, 1, f);
    fwrite(&brate, 4, 1, f); fwrite(&align, 2, 1, f); fwrite(&bits, 2, 1, f);
    fwrite("data", 1, 4, f); fwrite(&bytes, 4, 1, f);
    for (double x : y) { short s = (short)lround(x*k); fwrite(&s, 2, 1, f); }
    fclose(f);
  }

  double toneLevel(const vector<double> &y, double f)
  {
    // Hann-windowed single DFT bin at f (Hz), in dB.
    int n = (int)y.size();
    std::complex<double> s(0.0, 0.0);
    for (int i = 0; i < n; i++)
    {
      double w = 0.5 - 0.5*cos(2.0*M_PI*i / (n - 1));
      s += w*y[i]*std::exp(std::complex<double>(0.0, -2.0*M_PI*f*i / FS));
    }
    return 20.0*log10(std::abs(s) + 1e-12);
  }
}

int main(int argc, char **argv)
{
  if (argc < 2) { fprintf(stderr, "space_probe speaker < points\n"); return 1; }
  if (vtlInitialize(argv[1]) != 0) { return 1; }
  string wavDir = (argc > 3) ? argv[2] : "";
  const int N = (argc > 3) ? std::max(W1, (int)(atof(argv[3])*FS)) : W1;
  Glottis *g = glottises[selectedGlottis];
  Glottis::Shape *modal = g->getShape("modal");
  if (modal == NULL) { fprintf(stderr, "no modal shape\n"); return 1; }
  int np = (int)g->controlParams.size();
  Synthesizer syn;
  syn.init(g, vocalTract, tdsModel);

  string line;
  while (std::getline(std::cin, line))
  {
    std::istringstream in(line);
    string id, vowel;
    double f0, p, lca, ia, pca, ta;
    if (!(in >> id >> vowel >> f0 >> p >> lca >> ia >> pca >> ta)) { continue; }
    int si = vocalTract->getShapeIndex(vowel);
    if (si < 0) { printf("%s error no-vowel\n", id.c_str()); fflush(stdout); continue; }
    for (int k = 0; k < VocalTract::NUM_PARAMS; k++) { vocalTract->params[k].x = vocalTract->shapes[si].param[k]; }
    vocalTract->calculateAll();
    Tube tube;
    vocalTract->getTube(&tube);

    vector<double> gp(Glottis::MAX_CONTROL_PARAMS, 0.0);
    for (int k = 0; k < np; k++) { gp[k] = modal->controlParam[k]; }
    gp[BodyCoverGlottis::FREQUENCY] = f0;
    gp[BodyCoverGlottis::ACT_LCA] = lca;
    gp[BodyCoverGlottis::ACT_IA] = ia;
    gp[BodyCoverGlottis::ACT_PCA] = pca;
    gp[BodyCoverGlottis::ACT_TA] = ta;

    syn.reset();
    vector<double> audio, flow, contact, mf, strain, post, all;
    for (int i = 0; i < N; i++)
    {
      double r = std::min(1.0, i / (0.02*FS));
      gp[BodyCoverGlottis::PRESSURE] = 10.0*p*(0.5 - 0.5*cos(M_PI*r));
      double out = syn.addSample(gp.data(), &tube, NULL);
      if (!wavDir.empty()) { all.push_back(out); }
      if ((i < W0) || (i >= W1)) { continue; }
      double inflow, outflow;
      tdsModel->getSectionFlow(Tube::UPPER_GLOTTIS_SECTION, inflow, outflow);
      audio.push_back(out);
      flow.push_back(inflow);
      contact.push_back(g->derivedParams[BodyCoverGlottis::CONTACT_AREA].x);
      mf.push_back(g->derivedParams[BodyCoverGlottis::MEASURED_F0].x);
      strain.push_back(g->derivedParams[BodyCoverGlottis::STRAIN].x);
      post.push_back(g->derivedParams[BodyCoverGlottis::POSTERIOR_AREA].x);
    }
    int n = (int)audio.size();
    if (!wavDir.empty()) { writeWav(wavDir + "/" + id + ".wav", all); }

    // F0 and periods from the model's own measure
    vector<double> voicedF0;
    for (double x : mf) { if (x > 0.0) { voicedF0.push_back(x); } }
    double voiced = (double)voicedF0.size() / n;
    double f0m = 0.0;
    if (!voicedF0.empty())
    {
      vector<double> s = voicedF0;
      std::nth_element(s.begin(), s.begin() + s.size() / 2, s.end());
      f0m = s[s.size() / 2];
    }
    vector<double> per;
    for (int i = 1; i < n; i++) { if ((mf[i] != mf[i - 1]) && (mf[i] > 0.0)) { per.push_back(1.0 / mf[i]); } }
    int alt = 0, nalt = 0;
    for (int i = 2; i < (int)per.size(); i++)
    {
      double d1 = per[i - 1] - per[i - 2], d2 = per[i] - per[i - 1];
      bool a = (d1*d2 < 0.0) && (fabs(d1) / per[i - 1] > 0.04) && (fabs(d2) / per[i] > 0.04);
      alt += a ? 1 : 0;
      nalt++;
    }

    double fmin = 1e30, fmax = -1e30, sq = 0.0, strainMean = 0.0;
    int nc = 0;
    for (int i = 0; i < n; i++)
    {
      fmin = std::min(fmin, flow[i]);
      fmax = std::max(fmax, flow[i]);
      sq += audio[i]*audio[i];
      nc += (contact[i] > 1e-4) ? 1 : 0;
      strainMean += strain[i] / n;
    }
    double level = 10.0*log10(sq / n + 1e-20);
    double postMean = 0.0;
    for (double x : post) { postMean += x / n; }
    double cqf = 1.0;
    {
      vector<double> s = flow;
      std::sort(s.begin(), s.end());
      double lo = s[(int)(0.01*(n - 1))], hi = s[(int)(0.99*(n - 1))];
      if (hi - lo > 1.0)
      {
        int c = 0;
        for (double x : flow) { c += (x < lo + 0.1*(hi - lo)) ? 1 : 0; }
        cqf = (double)c / n;
      }
    }

    double h1h2 = 0.0, shr = -60.0, hnr = 0.0;
    double f = (f0m > 0.0) ? f0m : f0;
    vector<double> d(n - 1);
    for (int i = 0; i < n - 1; i++) { d[i] = flow[i + 1] - flow[i]; }
    h1h2 = toneLevel(d, f) - toneLevel(d, 2.0*f);
    shr = toneLevel(audio, 0.5*f) - toneLevel(audio, f);
    // Energy near F0 (harmonic 1) vs. 2-5 kHz, from the flow derivative, by summing DFT bins.
    double drop;
    {
      double e1 = 0.0, eh = 0.0;
      double df = (double)FS / n;
      for (int b = 1; b*df < 5000.0; b++)
      {
        double fb = b*df;
        bool near = (fb > 0.5*f) && (fb < 1.5*f), high = (fb > 2000.0);
        if (!near && !high) { continue; }
        double e = pow(10.0, toneLevel(d, fb) / 10.0);
        if (near) { e1 += e; } else { eh += e; }
      }
      drop = 10.0*log10(e1 + 1e-30) - 10.0*log10(eh + 1e-30);
    }
    // HNR from the normalized autocorrelation of the audio at the period (+-3 %).
    {
      int T = (int)lround(FS / f);
      double best = -1.0;
      for (int L = (int)(0.97*T); L <= (int)(1.03*T) + 1; L++)
      {
        if (L <= 0 || L >= n / 2) { continue; }
        double xy = 0.0, xx = 0.0, yy = 0.0;
        for (int i = 0; i + L < n; i++) { xy += audio[i]*audio[i + L]; xx += audio[i]*audio[i]; yy += audio[i + L]*audio[i + L]; }
        best = std::max(best, xy / sqrt(xx*yy + 1e-30));
      }
      best = std::min(0.999999, std::max(1e-6, best));
      hnr = 10.0*log10(best / (1.0 - best));
    }
    printf("%s %.3f %.2f %.3f %.2f %.2f %.3f %.2f %.2f %.2f %.2f %.2f %.4f %.3f %.2f %.4f\n", id.c_str(), voiced, f0m,
      (f0m > 0.0) ? 12.0*log2(f0m / f0) : 0.0, fmax - fmin, fmin, (double)nc / n, h1h2, shr, hnr,
      nalt ? 100.0*alt / nalt : 0.0, level, strainMean, cqf, drop, postMean);
    fflush(stdout);
  }
  return 0;
}
