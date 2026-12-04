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

#ifndef __HIGH_LEVEL_BODY_COVER_GLOTTIS_H__
#define __HIGH_LEVEL_BODY_COVER_GLOTTIS_H__

#include "BodyCoverGlottis.h"

// ****************************************************************************
/// The body-cover glottis with two rules on top that a speaker would follow
/// without thinking of them, decided from the control parameters of each
/// sample (so a gestural score needs no special gestures):
/// - the lung pressure rises with F0: P = P_gesture * (F0/F0_ref)^k, with F0
///   low-passed, within [min, max], and not below P_gesture during consonants;
/// - the register: the TA activation (and, if set, the LCA and IA activations)
///   rises with F0 around a break frequency (a sigmoid in semitones), during
///   vowels only.
/// - optionally (with the physiological F0 mode, static "F0 control" 0), the CT
///   activation from the F0 target by inverting a table of F0 over CT (at 800 Pa
///   and TA .455, shifted by the pressure and TA), with a slow integral
///   correction from the measured F0. The strain then follows from the posture
///   model, as without F0 control.
/// Consonants are told by the abduction of the glottal shape: the sum of the
/// LCA and IA activations below a reference, plus the PCA activation.
/// With the default static parameters (exponent 0, TA rise 0) the output is
/// that of the body-cover glottis.
// ****************************************************************************

class HighLevelBodyCoverGlottis : public BodyCoverGlottis
{
public:
  enum HighLevelStaticParamIndex
  {
    PRESSURE_EXPONENT = BodyCoverGlottis::NUM_STATIC_PARAMS,
    PRESSURE_REFERENCE_F0,
    PRESSURE_SMOOTHING,
    PRESSURE_MIN_RATIO,
    PRESSURE_MAX_RATIO,
    CONSONANT_PRESSURE_FLOOR,
    REGISTER_TA_RISE,
    REGISTER_BREAK_F0,
    REGISTER_WIDTH,
    REGISTER_HYSTERESIS,
    REGISTER_TIME_CONSTANT,
    CONSONANT_ADDUCTION,
    CONSONANT_WIDTH,
    REGISTER_LCA_RISE,
    REGISTER_IA_RISE,
    CT_FROM_F0,
    CT_FIXED,
    CT_TABLE_FIRST,                        // F0 at CT 0, 0.1, ..., 1
    CT_TABLE_LAST = CT_TABLE_FIRST + 10,
    CT_TABLE_PRESSURE_EXPONENT,
    CT_TABLE_TA_SLOPE,
    CT_FEEDBACK_GAIN,
    CT_FEEDBACK_TIME_CONSTANT,
    CT_FEEDBACK_LIMIT,
    REGISTER_PCA_RISE,                     // appended: older speakers keep the defaults (0)
    REGISTER_PRESSURE_RISE,
    NUM_HIGH_LEVEL_STATIC_PARAMS
  };

  enum HighLevelDerivedParamIndex
  {
    PRESSURE_RATIO = BodyCoverGlottis::NUM_DERIVED_PARAMS,
    TA_RISE,
    CONSONANT_WEIGHT,
    CT_CORRECTION,
    NUM_HIGH_LEVEL_DERIVED_PARAMS
  };

  HighLevelBodyCoverGlottis();

  string getName();
  void resetMotion();
  void incTime(const double timeIncrement_s, const double pressure_dPa[]);
  void calcGeometry();

private:
  double getConsonantWeight() const;
  double getPressureRatio(double weight) const;
  double getTargetRise(double rise) const;
  double getTargetTaRise() const;
  double getMappedCt(double f0, double ta, double pressure_dPa) const;
  double getMapSlope(double f0, double ta, double pressure_dPa) const;
  double getTableOctaves(int i) const;
  double getTablePosition(double f0, double ta, double pressure_dPa, int &segment) const;

  bool initialized;
  bool upperRegister;
  double inputF0_Hz, inputPressure_dPa, inputTa;     // control params as given
  double inputLca, inputIa, inputPca;
  double writtenPressure_dPa, writtenTa;              // ... and as changed here
  double writtenLca, writtenIa, writtenPca;
  double smoothLogF0;     // low-passed ln(F0) for the pressure
  double taRise;          // low-passed rise of the TA activation
  double lcaRise, iaRise, pcaRise, pressureRise; // ... of the LCA and IA activations
  double ctCorrection;    // integral correction of the CT activation
  double lastWeight;
};

#endif
