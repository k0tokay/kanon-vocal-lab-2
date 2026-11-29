# make : builds build/ges_probe, build/posture_map and build/space_probe (not committed).
B = ../../backend
SRC = $(filter-out $(B)/SoundLib.cpp $(B)/VocalTractLabApi.cpp,$(wildcard $(B)/*.cpp))
OBJ = $(patsubst $(B)/%.cpp,build/obj/%.o,$(SRC))
CXXFLAGS = -std=c++14 -O2 -w -I$(B)
all: build/ges_probe build/posture_map build/space_probe
build/posture_map: posture_map.cpp $(OBJ) $(B)/VocalTractLabApi.cpp
	$(CXX) $(CXXFLAGS) posture_map.cpp $(OBJ) -o $@
build/tract_imp: tract_imp.cpp $(OBJ) $(B)/VocalTractLabApi.cpp
	$(CXX) $(CXXFLAGS) tract_imp.cpp $(OBJ) -o $@
build/space_wav: space_probe.cpp $(OBJ) $(B)/VocalTractLabApi.cpp
	$(CXX) $(CXXFLAGS) space_probe.cpp $(OBJ) -o $@
build/space_probe: space_probe.cpp $(OBJ) $(B)/VocalTractLabApi.cpp
	$(CXX) $(CXXFLAGS) space_probe.cpp $(OBJ) -o $@
build/ges_probe: ges_probe.cpp $(OBJ) $(B)/VocalTractLabApi.cpp
	$(CXX) $(CXXFLAGS) ges_probe.cpp $(OBJ) -o $@
build/obj/%.o: $(B)/%.cpp $(wildcard $(B)/*.h)
	@mkdir -p build/obj
	$(CXX) $(CXXFLAGS) -c $< -o $@
