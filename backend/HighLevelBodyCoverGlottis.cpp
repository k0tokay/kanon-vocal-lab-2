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
    { "Register IA rise", "register_ia_rise", "", 100, "%", -1.0, 1.0, 0.0, 0.0 }
  };

  Parameter dp[NUM_HIGH_LEVEL_DERIVED_PARAMS - BodyCoverGlottis::NUM_DERIVED_PARAMS] =
  {
    { "Pressure ratio", "pressure_ratio", "", 1, "", 0.0, 4.0, 0.0, 0.0 },
    { "TA rise", "ta_rise", "", 100, "%", -1.0, 1.0, 0.0, 0.0 },
    { "Consonant weight", "consonant_weight", "", 1, "", 0.0, 1.0, 0.0, 0.0 }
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
  writtenPressure_dPa = writtenTa = writtenLca = writtenIa = -1.0;
  smoothLogF0 = 0.0;
  taRise = lcaRise = iaRise = 0.0;
}


double HighLevelBodyCoverGlottis::getConsonantWeight() const
{
  double adduction = inputLca + inputIa;
  double a = std::max(0.0, staticParams[CONSONANT_ADDUCTION].x - adduction) + controlParams[ACT_PCA].x;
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

  if (!initialized)
  {
    smoothLogF0 = log(std::max(1.0, inputF0_Hz));
    double st = (inputF0_Hz > 0.0) ? 12.0*log2(inputF0_Hz / staticParams[REGISTER_BREAK_F0].x) : -100.0;
    upperRegister = (st > 0.0);
    taRise = getTargetTaRise();
    lcaRise = getTargetRise(staticParams[REGISTER_LCA_RISE].x);
    iaRise = getTargetRise(staticParams[REGISTER_IA_RISE].x);
    initialized = true;
  }

  double w = getConsonantWeight();
  double ratio = getPressureRatio(w);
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
  controlParams[ACT_IA].x = writtenIa;

  BodyCoverGlottis::calcGeometry();

  derivedParams[PRESSURE_RATIO].x = ratio;
  derivedParams[TA_RISE].x = writtenTa - inputTa;
  derivedParams[CONSONANT_WEIGHT].x = w;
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

  BodyCoverGlottis::incTime(dt, pressure_dPa);
}
