// ****************************************************************************
// This file is part of VocalTractLab.
// Copyright (C) 2025, Peter Birkholz, Dresden, Germany
// www.vocaltractlab.de
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program. If not, see <http://www.gnu.org/licenses/>.
//
// ****************************************************************************

#include "HighLevelBodyCoverGlottis.h"
#include <cmath>
#include <algorithm>

HighLevelBodyCoverGlottis::HighLevelBodyCoverGlottis()
{
  const int N = NUM_HIGH_LEVEL_STATIC_PARAMS - BodyCoverGlottis::NUM_STATIC_PARAMS;
  Parameter sp[N] =
  {
    // Lung pressure P = P_gesture * (F0/F0_ref)^k. k = 0 leaves the pressure as it is.
    { "Pressure F0 exponent", "pressure_f0_exponent", "", 1, "", 0.0, 4.0, 0.0, 0.0 },
    { "Pressure reference F0", "pressure_reference_f0", "Hz", 1, "Hz", 50.0, 1000.0, 220.0, 0.0 },
    // Time constant of the low pass of ln(F0) for the pressure.
    { "Pressure F0 smoothing", "pressure_f0_smoothing", "s", 1000, "ms", 0.001, 1.0, 0.05, 0.0 },
    { "Pressure min ratio", "pressure_min_ratio", "", 1, "", 0.1, 1.0, 0.5, 0.0 },
    { "Pressure max ratio", "pressure_max_ratio", "", 1, "", 1.0, 4.0, 2.5, 0.0 },
    // During consonants the ratio is not below this value (0: no floor).
    { "Consonant pressure floor", "consonant_pressure_floor", "", 1, "", 0.0, 2.0, 1.0, 0.0 },
    // TA activation added in vowels: rise / (1 + exp(-(st(F0) - st(break)) / width)).
    { "Register TA rise", "register_ta_rise", "", 100, "%", -1.0, 1.0, 0.0, 0.0 },
    { "Register break F0", "register_break_f0", "Hz", 1, "Hz", 100.0, 1000.0, 330.0, 0.0 },
    { "Register width", "register_width", "st", 1, "st", 0.1, 12.0, 2.0, 0.0 },
    // The break is this much higher on the way up than on the way down.
    { "Register hysteresis", "register_hysteresis", "st", 1, "st", 0.0, 12.0, 0.0, 0.0 },
    { "Register time constant", "register_time_constant", "s", 1000, "ms", 0.001, 0.5, 0.02, 0.0 },
    // Consonant weight = (max(0, adduction - LCA - IA) + PCA) / width, within [0, 1].
    { "Consonant adduction", "consonant_adduction", "", 1, "", 0.0, 2.0, 1.0, 0.0 },
    { "Consonant width", "consonant_width", "", 1, "", 0.01, 1.0, 0.1, 0.0 },
    // LCA and IA activations added in vowels, with the same sigmoid as the TA rise.
    { "Register LCA rise", "register_lca_rise", "", 100, "%", -1.0, 1.0, 0.0, 0.0 },
    { "Register IA rise", "register_ia_rise", "", 100, "%", -1.0, 1.0, 0.0, 0.0 },
    // CT from the F0 target by the table below (meant for "F0 control" = 0).
    { "CT from F0", "ct_from_f0", "", 1, "", 0.0, 1.0, 0.0, 0.0 },
    // A constant CT instead of the table when >= 0 (for measuring the table).
    { "CT fixed", "ct_fixed", "", 1, "", -1.0, 1.0, -1.0, 0.0 },
    // F0 at CT = 0, 0.1, ..., 1 at 800 Pa and TA 0.455 (noygmae-b, ct_sweep.py, /a/ /e/).
    { "CT table F0 at 0.0", "ct_table_f0_00", "Hz", 1, "Hz", 30.0, 1500.0, 120.8, 0.0 },
    { "CT table F0 at 0.1", "ct_table_f0_01", "Hz", 1, "Hz", 30.0, 1500.0, 127.1, 0.0 },
    { "CT table F0 at 0.2", "ct_table_f0_02", "Hz", 1, "Hz", 30.0, 1500.0, 182.5, 0.0 },
    { "CT table F0 at 0.3", "ct_table_f0_03", "Hz", 1, "Hz", 30.0, 1500.0, 234.8, 0.0 },
    { "CT table F0 at 0.4", "ct_table_f0_04", "Hz", 1, "Hz", 30.0, 1500.0, 273.4, 0.0 },
    { "CT table F0 at 0.5", "ct_table_f0_05", "Hz", 1, "Hz", 30.0, 1500.0, 299.0, 0.0 },
    { "CT table F0 at 0.6", "ct_table_f0_06", "Hz", 1, "Hz", 30.0, 1500.0, 324.1, 0.0 },
    { "CT table F0 at 0.7", "ct_table_f0_07", "Hz", 1, "Hz", 30.0, 1500.0, 349.0, 0.0 },
    { "CT table F0 at 0.8", "ct_table_f0_08", "Hz", 1, "Hz", 30.0, 1500.0, 360.2, 0.0 },
    { "CT table F0 at 0.9", "ct_table_f0_09", "Hz", 1, "Hz", 30.0, 1500.0, 373.2, 0.0 },
    { "CT table F0 at 1.0", "ct_table_f0_10", "Hz", 1, "Hz", 30.0, 1500.0, 382.3, 0.0 },
    // log2 F0 rises by exponent*log2(P/800 Pa) + TA slope*(TA - 0.455).
    { "CT table pressure exponent", "ct_table_pressure_exponent", "", 1, "", -2.0, 2.0, 0.2, 0.0 },
    { "CT table TA slope", "ct_table_ta_slope", "", 1, "", -4.0, 4.0, 0.24, 0.0 },
    // d(correction)/dt = gain * dCT/dlog2(F0) * log2(F0/measured) / time constant, in vowels.
    { "CT feedback gain", "ct_feedback_gain", "", 1, "", 0.0, 4.0, 0.0, 0.0 },
    { "CT feedback time constant", "ct_feedback_time_constant", "s", 1000, "ms", 0.005, 2.0, 0.15, 0.0 },
    { "CT feedback limit", "ct_feedback_limit", "", 1, "", 0.0, 1.0, 0.3, 0.0 },
    // In the upper register: PCA + rise (breathiness of the register), and the pressure ratio x (1 + rise)
    // (the level step at the break). Both follow the same sigmoid, hysteresis and time constant as TA.
    { "Register PCA rise", "register_pca_rise", "", 100, "%", -1.0, 1.0, 0.0, 0.0 },
    { "Register pressure rise", "register_pressure_rise", "", 100, "%", -0.9, 2.0, 0.0, 0.0 }
  };

  Parameter dp[NUM_HIGH_LEVEL_DERIVED_PARAMS - BodyCoverGlottis::NUM_DERIVED_PARAMS] =
  {
    { "Pressure ratio", "pressure_ratio", "", 1, "", 0.0, 4.0, 0.0, 0.0 },
    { "TA rise", "ta_rise", "", 100, "%", -1.0, 1.0, 0.0, 0.0 },
    { "Consonant weight", "consonant_weight", "", 1, "", 0.0, 1.0, 0.0, 0.0 },
    { "CT correction", "ct_correction", "", 1, "", -1.0, 1.0, 0.0, 0.0 }
  };

  for (int i = 0; i < N; i++) { sp[i].x = sp[i].neutral; staticParams.push_back(sp[i]); }
  for (int i = 0; i < NUM_HIGH_LEVEL_DERIVED_PARAMS - BodyCoverGlottis::NUM_DERIVED_PARAMS; i++)
  {
    derivedParams.push_back(dp[i]);
  }

  resetMotion();
  calcGeometry();
}


string HighLevelBodyCoverGlottis::getName()
{
  return string("High-level body-cover glottis");
}


void HighLevelBodyCoverGlottis::resetMotion()
{
  BodyCoverGlottis::resetMotion();
  initialized = false;
  upperRegister = false;
  inputF0_Hz = controlParams[FREQUENCY].x;
  inputPressure_dPa = controlParams[PRESSURE].x;
  inputTa = controlParams[ACT_TA].x;
  inputLca = controlParams[ACT_LCA].x;
  inputIa = controlParams[ACT_IA].x;
  inputPca = controlParams[ACT_PCA].x;
  writtenPressure_dPa = writtenTa = writtenLca = writtenIa = writtenPca = -1.0;
  smoothLogF0 = 0.0;
  taRise = lcaRise = iaRise = pcaRise = pressureRise = 0.0;
  ctCorrection = 0.0;
  lastWeight = 0.0;
}


double HighLevelBodyCoverGlottis::getConsonantWeight() const
{
  double adduction = inputLca + inputIa;
  double a = std::max(0.0, staticParams[CONSONANT_ADDUCTION].x - adduction) + inputPca;
  return std::min(1.0, std::max(0.0, a / staticParams[CONSONANT_WIDTH].x));
}


double HighLevelBodyCoverGlottis::getPressureRatio(double weight) const
{
  double k = staticParams[PRESSURE_EXPONENT].x;
  if (k == 0.0) { return 1.0; }
  double ratio = pow(exp(smoothLogF0) / staticParams[PRESSURE_REFERENCE_F0].x, k);
  ratio = std::min(staticParams[PRESSURE_MAX_RATIO].x, std::max(staticParams[PRESSURE_MIN_RATIO].x, ratio));
  double floor = staticParams[CONSONANT_PRESSURE_FLOOR].x;
  if (floor > 0.0) { ratio += weight*(std::max(ratio, floor) - ratio); }
  return ratio;
}


double HighLevelBodyCoverGlottis::getTargetTaRise() const
{
  return getTargetRise(staticParams[REGISTER_TA_RISE].x);
}


double HighLevelBodyCoverGlottis::getTargetRise(double rise) const
{
  if ((rise == 0.0) || (inputF0_Hz <= 0.0)) { return 0.0; }
  double st = 12.0*log2(inputF0_Hz / staticParams[REGISTER_BREAK_F0].x);
  double h = 0.5*staticParams[REGISTER_HYSTERESIS].x;
  double center = upperRegister ? -h : h;
  return rise / (1.0 + exp(-(st - center) / staticParams[REGISTER_WIDTH].x));
}


/// The table in octaves re 220 Hz, made non-decreasing.
double HighLevelBodyCoverGlottis::getTableOctaves(int i) const
{
  double g = -100.0;
  for (int k = 0; k <= i; k++)
  {
    g = std::max(g + 1e-6, log2(std::max(1.0, staticParams[CT_TABLE_FIRST + k].x) / 220.0));
  }
  return g;
}


/// Position of the F0 target in the table, in steps of 0.1 CT (0 to 10).
double HighLevelBodyCoverGlottis::getTablePosition(double f0, double ta, double pressure_dPa, int &segment) const
{
  double l = log2(std::max(1.0, f0) / 220.0) -
    staticParams[CT_TABLE_PRESSURE_EXPONENT].x*log2(std::max(100.0, pressure_dPa) / 8000.0) -
    staticParams[CT_TABLE_TA_SLOPE].x*(ta - 0.455);
  double lo = getTableOctaves(0);
  segment = 0;
  if (l <= lo) { return 0.0; }
  for (int i = 0; i < 10; i++)
  {
    double hi = getTableOctaves(i + 1);
    if (l < hi) { segment = i; return i + (l - lo) / (hi - lo); }
    lo = hi;
  }
  segment = 9;
  return 10.0;
}


double HighLevelBodyCoverGlottis::getMappedCt(double f0, double ta, double pressure_dPa) const
{
  if (staticParams[CT_FIXED].x >= 0.0) { return staticParams[CT_FIXED].x; }
  int segment;
  return 0.1*getTablePosition(f0, ta, pressure_dPa, segment);
}


/// d(CT)/d(log2 F0) of the table where the target is, at most 2.
double HighLevelBodyCoverGlottis::getMapSlope(double f0, double ta, double pressure_dPa) const
{
  int i;
  getTablePosition(f0, ta, pressure_dPa, i);
  return std::min(2.0, 0.1 / (getTableOctaves(i + 1) - getTableOctaves(i)));
}


// ****************************************************************************
/// Changes the pressure and the TA activation of the control parameters, which
/// the synthesizer sets anew before each call. A value that is still the one
/// written here is not taken as new input.
// ****************************************************************************

void HighLevelBodyCoverGlottis::calcGeometry()
{
  inputF0_Hz = controlParams[FREQUENCY].x;
  if (controlParams[PRESSURE].x != writtenPressure_dPa) { inputPressure_dPa = controlParams[PRESSURE].x; }
  if (controlParams[ACT_TA].x != writtenTa) { inputTa = controlParams[ACT_TA].x; }
  if (controlParams[ACT_LCA].x != writtenLca) { inputLca = controlParams[ACT_LCA].x; }
  if (controlParams[ACT_IA].x != writtenIa) { inputIa = controlParams[ACT_IA].x; }
  if (controlParams[ACT_PCA].x != writtenPca) { inputPca = controlParams[ACT_PCA].x; }

  if (!initialized)
  {
    smoothLogF0 = log(std::max(1.0, inputF0_Hz));
    double st = (inputF0_Hz > 0.0) ? 12.0*log2(inputF0_Hz / staticParams[REGISTER_BREAK_F0].x) : -100.0;
    upperRegister = (st > 0.0);
    taRise = getTargetTaRise();
    lcaRise = getTargetRise(staticParams[REGISTER_LCA_RISE].x);
    iaRise = getTargetRise(staticParams[REGISTER_IA_RISE].x);
    pcaRise = getTargetRise(staticParams[REGISTER_PCA_RISE].x);
    pressureRise = getTargetRise(staticParams[REGISTER_PRESSURE_RISE].x);
    initialized = true;
  }

  double w = getConsonantWeight();
  double ratio = getPressureRatio(w);
  ratio *= 1.0 + (1.0 - w)*pressureRise;
  writtenPressure_dPa = inputPressure_dPa*ratio;
  writtenTa = inputTa;
  if (taRise != 0.0) { writtenTa = std::min(1.0, std::max(0.0, inputTa + (1.0 - w)*taRise)); }
  writtenLca = inputLca;
  if (lcaRise != 0.0) { writtenLca = std::min(1.0, std::max(0.0, inputLca + (1.0 - w)*lcaRise)); }
  writtenIa = inputIa;
  if (iaRise != 0.0) { writtenIa = std::min(1.0, std::max(0.0, inputIa + (1.0 - w)*iaRise)); }
  controlParams[PRESSURE].x = writtenPressure_dPa;
  controlParams[ACT_TA].x = writtenTa;
  controlParams[ACT_LCA].x = writtenLca;
  writtenPca = inputPca;
  if (pcaRise != 0.0) { writtenPca = std::min(1.0, std::max(0.0, inputPca + (1.0 - w)*pcaRise)); }
  controlParams[ACT_IA].x = writtenIa;
  controlParams[ACT_PCA].x = writtenPca;
  if (staticParams[CT_FROM_F0].x >= 0.5)
  {
    // Flutter as in the F0 control (Klatt and Klatt, 1990).
    double t = getTime();
    double f0 = inputF0_Hz;
    f0 += (controlParams[FLUTTER].x / 100.0)*(f0 / 100.0)*(sin(2.0*M_PI*12.7*t) + sin(2.0*M_PI*7.1*t) + sin(2.0*M_PI*4.7*t));
    double ct = getMappedCt(f0, writtenTa, writtenPressure_dPa) + ctCorrection;
    controlParams[ACT_CT].x = std::min(1.0, std::max(0.0, ct));
  }
  lastWeight = w;

  BodyCoverGlottis::calcGeometry();

  derivedParams[PRESSURE_RATIO].x = ratio;
  derivedParams[TA_RISE].x = writtenTa - inputTa;
  derivedParams[CONSONANT_WEIGHT].x = w;
  derivedParams[CT_CORRECTION].x = ctCorrection;
}


void HighLevelBodyCoverGlottis::incTime(const double dt, const double pressure_dPa[])
{
  if (inputF0_Hz > 0.0)
  {
    double tau = staticParams[PRESSURE_SMOOTHING].x;
    smoothLogF0 += (log(inputF0_Hz) - smoothLogF0)*dt / (tau + dt);

    double st = 12.0*log2(inputF0_Hz / staticParams[REGISTER_BREAK_F0].x);
    double h = 0.5*staticParams[REGISTER_HYSTERESIS].x;
    if ((!upperRegister) && (st > h)) { upperRegister = true; }
    else if ((upperRegister) && (st < -h)) { upperRegister = false; }
  }
  double tau = staticParams[REGISTER_TIME_CONSTANT].x;
  taRise += (getTargetTaRise() - taRise)*dt / (tau + dt);
  lcaRise += (getTargetRise(staticParams[REGISTER_LCA_RISE].x) - lcaRise)*dt / (tau + dt);
  iaRise += (getTargetRise(staticParams[REGISTER_IA_RISE].x) - iaRise)*dt / (tau + dt);
  pcaRise += (getTargetRise(staticParams[REGISTER_PCA_RISE].x) - pcaRise)*dt / (tau + dt);
  pressureRise += (getTargetRise(staticParams[REGISTER_PRESSURE_RISE].x) - pressureRise)*dt / (tau + dt);

  BodyCoverGlottis::incTime(dt, pressure_dPa);

  // Slow correction of the CT activation from the measured F0, in vowels only.
  if ((staticParams[CT_FROM_F0].x >= 0.5) && (staticParams[CT_FEEDBACK_GAIN].x > 0.0))
  {
    double measured = getMeasuredF0();
    double tauFb = staticParams[CT_FEEDBACK_TIME_CONSTANT].x;
    double limit = staticParams[CT_FEEDBACK_LIMIT].x;
    if ((measured > 0.0) && (inputF0_Hz > 0.0) && (lastWeight < 0.5) && (staticParams[CT_FIXED].x < 0.0))
    {
      double e = log2(inputF0_Hz / measured);
      if (fabs(e) < 0.5)
      {
        ctCorrection += staticParams[CT_FEEDBACK_GAIN].x*getMapSlope(inputF0_Hz, writtenTa, writtenPressure_dPa)*e*dt / tauFb;
        ctCorrection = std::min(limit, std::max(-limit, ctCorrection));
      }
    }
    else if (measured <= 0.0)
    {
      ctCorrection *= 1.0 - dt / (4.0*tauFb);    // forgets during long pauses
    }
  }
}
