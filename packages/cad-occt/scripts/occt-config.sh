# Sourced by the build scripts: what of OCCT the core is built on, in one place for every build (the modules',
# scripts/occt.sh and core.sh; the native library's, occt-native.sh and library.sh) and every platform.
#
# OCCT_OPTIONS: OCCT's CMake configuration. Every module off but FoundationClasses; TKBinXCAF and TKDESTEP, with
# what they pull in (OCCT's CMake resolves them); static libraries; OCCT's range and null checks on
# (BUILD_RELEASE_DISABLE_EXCEPTIONS=OFF: a release build's default leaves them out), so that much of what a damaged
# file breaks is thrown and refused rather than read past (README.md, "Damaged files"); no FreeType, RapidJSON,
# Draco, TBB, FreeImage, OpenVR, FFmpeg, VTK, Tcl/Tk, Eigen or jemalloc: OCCT alone (LGPL 2.1 with the Open CASCADE
# exception), no other licence enters.
OCCT_OPTIONS=(
  -DCMAKE_BUILD_TYPE=Release -DBUILD_LIBRARY_TYPE=Static
  -DBUILD_MODULE_FoundationClasses=ON -DBUILD_MODULE_ModelingData=OFF -DBUILD_MODULE_ModelingAlgorithms=OFF
  -DBUILD_MODULE_Visualization=OFF -DBUILD_MODULE_ApplicationFramework=OFF -DBUILD_MODULE_DataExchange=OFF
  -DBUILD_MODULE_Draw=OFF "-DBUILD_ADDITIONAL_TOOLKITS=TKBinXCAF TKDESTEP"
  -DUSE_FREETYPE=OFF -DUSE_RAPIDJSON=OFF -DUSE_DRACO=OFF -DUSE_TBB=OFF -DUSE_FREEIMAGE=OFF -DUSE_OPENVR=OFF
  -DUSE_FFMPEG=OFF -DUSE_VTK=OFF -DUSE_TK=OFF -DUSE_EIGEN=OFF -DUSE_JEMALLOC=OFF
  -DBUILD_DOC_Overview=OFF -DBUILD_GTEST=OFF -DBUILD_RELEASE_DISABLE_EXCEPTIONS=OFF
)
# Natively besides: no window system (Emscripten's build has none to turn off). TKService is linked for the two
# classes a visual material holds, and links no X11, OpenGL, GLES or Direct3D with these off. The install laid out as
# on Unix on every system (include/opencascade, lib/), Windows too, where OCCT's default is a layout of its own. On
# macOS, OCCT and the library are built for MACOS_DEPLOYMENT_TARGET and later, which the wheel's tag names.
MACOS_DEPLOYMENT_TARGET=11.0
OCCT_NATIVE_OPTIONS=(-DCMAKE_POSITION_INDEPENDENT_CODE=ON -DUSE_XLIB=OFF -DUSE_OPENGL=OFF -DUSE_GLES2=OFF -DUSE_D3D=OFF
                     -DINSTALL_DIR_LAYOUT=Unix)

# The toolkits the core's code reaches (README.md, "What the core links"), in link order: no visualization -- the
# document is read by a plain application with BinXCAF's drivers, not XCAFApp_Application, whose presentation
# driver would link AIS, PrsDim, HLR and fonts. The step build adds OCCT's STEP reader and writer.
OCCT_TOOLKITS=(TKBinXCAF TKXCAF TKService TKBin TKBinL TKCAF TKLCAF TKCDF TKMesh TKShHealing TKBO TKTopAlgo
               TKGeomAlgo TKBRep TKGeomBase TKG3d TKG2d TKMath TKernel)
OCCT_STEP_TOOLKITS=(TKDESTEP TKXSBase "${OCCT_TOOLKITS[@]}")
