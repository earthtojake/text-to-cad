// The pinned kernel the in-browser build stages: Pyodide's core and one wheel per package, each with its URL and sha256.
// `slim`: a wheel kept without its texture images (its colour maps kept), checked against `<file>.sha256` beside it.
export default {
 "schema": "cad wasm kernel lock/1",
 "pyodide": "314.0.8",
 "python": "3.14",
 "deferred": [
  "scipy",
  "IPython",
  "requests",
  "pygments",
  "prompt_toolkit",
  "fontTools"
 ],
 "core": [
  {
   "file": "pyodide.mjs",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs",
   "sha256": "1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70"
  },
  {
   "file": "pyodide.asm.mjs",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.asm.mjs",
   "sha256": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972"
  },
  {
   "file": "pyodide.asm.wasm",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.asm.wasm",
   "sha256": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329"
  },
  {
   "file": "python_stdlib.zip",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/python_stdlib.zip",
   "sha256": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28"
  },
  {
   "file": "pyodide-lock.json",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide-lock.json",
   "sha256": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010"
  }
 ],
 "packages": [
  {
   "name": "numpy",
   "version": "2.4.6",
   "file": "numpy-2.4.6-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/numpy-2.4.6-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "sha256": "a292c1f5d7d8a2208cd5e94fc467604c131cabcd2fc14fed6eefde121e7fabdf"
  },
  {
   "name": "scipy",
   "version": "1.18.0",
   "file": "scipy-1.18.0-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/scipy-1.18.0-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "sha256": "17ee329a957863516d1bb6a6aaa0c60576fac027e9cd3d43de27f58b5b599b50"
  },
  {
   "name": "pillow",
   "version": "12.2.0",
   "file": "pillow-12.2.0-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pillow-12.2.0-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "sha256": "e29838b7a756e4ee0f27a9cfa9a387ee0dfa2e9dd44be2dd595130b9f9d93ac3"
  },
  {
   "name": "fonttools",
   "version": "4.62.1",
   "file": "fonttools-4.62.1-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/fonttools-4.62.1-py3-none-any.whl",
   "sha256": "0d1516e073fd0a8d8e6d9af46417b6a26209a42518024a18f7085e72d2599605"
  },
  {
   "name": "requests",
   "version": "2.33.1",
   "file": "requests-2.33.1-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/requests-2.33.1-py3-none-any.whl",
   "sha256": "6d62c51c4e7707386bfc2ef54845c16cdaeb99606c064357cccfe4d621285175"
  },
  {
   "name": "ipython",
   "version": "9.12.0",
   "file": "ipython-9.12.0-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/ipython-9.12.0-py3-none-any.whl",
   "sha256": "0ae2295a90e56496d2a25e8c44ea4d5a5cfb891cca8439eb61d06b68ef145d9a"
  },
  {
   "name": "shapely",
   "version": "2.1.2",
   "file": "shapely-2.1.2-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/shapely-2.1.2-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "sha256": "0c2dec4d6d251e53007db02416d0163e272a161dbb9248d31a841032098e75a3"
  },
  {
   "name": "wrapt",
   "version": "2.1.2",
   "file": "wrapt-2.1.2-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/wrapt-2.1.2-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "sha256": "d81ec96c3ab62b7813dc80f335926ad4a71a6c0111ae603d1813efffcf0725a3"
  },
  {
   "name": "packaging",
   "version": "26.1",
   "file": "packaging-26.1-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/packaging-26.1-py3-none-any.whl",
   "sha256": "565acbbea54da30348b6d68b6a54373e6f777987db9f1db6966b4b3a5060d303"
  },
  {
   "name": "pyparsing",
   "version": "3.3.2",
   "file": "pyparsing-3.3.2-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyparsing-3.3.2-py3-none-any.whl",
   "sha256": "f0dd8225b5f8e945980b400bd465b4b90cb0498a2eede0d9dbea98372f6110c5"
  },
  {
   "name": "platformdirs",
   "version": "4.9.4",
   "file": "platformdirs-4.9.4-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/platformdirs-4.9.4-py3-none-any.whl",
   "sha256": "1de70d009fc1521dada980ea569604573b6dbf3bc2cd24bbf4a99a2e0da5ce1d"
  },
  {
   "name": "build123d",
   "version": "0.14.0",
   "file": "build123d-0.14.0-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/b6/54/7fe391c5e36fb89b672cbda86694595d29d95d7e0e9d11b10d2f599f5a3a/build123d-0.14.0-py3-none-any.whl",
   "sha256": "d1707697e439dc0479e435caf44c1898dbaa435c896f063e13c4aad09e87edd6"
  },
  {
   "name": "bd-materials",
   "version": "0.2.6",
   "file": "bd_materials-0.2.6-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/18/61/118b3c58f74724b6d11b86a53d63eefbe988747d3291d763d99652263f11/bd_materials-0.2.6-py3-none-any.whl",
   "sha256": "1eee8785e0b767dcba39714be32694bc570cef0cd77888063525e207a8012d1a"
  },
  {
   "name": "threejs-materials",
   "version": "1.2.5",
   "file": "threejs_materials-1.2.5-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/d5/ea/d2980e85afcc62e2a9c032c012009e3d50ec15f9b66ec1097463e65aa55e/threejs_materials-1.2.5-py3-none-any.whl",
   "sha256": "e622264388045fa35612b514ddaedecb213831c98aa0b140a101bbf3fdd527a6",
   "slim": true
  },
  {
   "name": "pygltflib",
   "version": "1.16.5",
   "file": "pygltflib-1.16.5-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/91/d6/7eb8a0e4eb30add2b76c957a41107a5f2ba26472d656e2733728bec0476b/pygltflib-1.16.5-py3-none-any.whl",
   "sha256": "41d3349c59dcf1586faeaee29c967be07ac2bf7cecdb8ae2b527da1f25afdaac"
  },
  {
   "name": "dataclasses-json",
   "version": "0.6.7",
   "file": "dataclasses_json-0.6.7-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/c3/be/d0d44e092656fe7a06b55e6103cbce807cdbdee17884a5367c68c9860853/dataclasses_json-0.6.7-py3-none-any.whl",
   "sha256": "0dbf33f26c8d5305befd61b39d2b3414e8a407bedc2834dea9b8d642666fb40a"
  },
  {
   "name": "marshmallow",
   "version": "3.26.2",
   "file": "marshmallow-3.26.2-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/be/2f/5108cb3ee4ba6501748c4908b908e55f42a5b66245b4cfe0c99326e1ef6e/marshmallow-3.26.2-py3-none-any.whl",
   "sha256": "013fa8a3c4c276c24d26d84ce934dc964e2aa794345a0f8c7e5a7191482c8a73"
  },
  {
   "name": "typing-inspect",
   "version": "0.9.0",
   "file": "typing_inspect-0.9.0-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/65/f3/107a22063bf27bdccf2024833d3445f4eea42b2e598abfbd46f6a63b6cb0/typing_inspect-0.9.0-py3-none-any.whl",
   "sha256": "9ee6fc59062311ef8547596ab6b955e1b8aa46242d854bfc78f4f6b0eff35f9f"
  },
  {
   "name": "mypy-extensions",
   "version": "1.2.0",
   "file": "mypy_extensions-1.2.0-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/b5/99/7b1adac7e97ce7bbda34792dc6e9b2f5cc5cffd1875883f78a818b2a2687/mypy_extensions-1.2.0-py3-none-any.whl",
   "sha256": "993e7a20aa5671eb41a7132cf555af30062da99729601601b9a8382b11cae768"
  },
  {
   "name": "deprecated",
   "version": "1.3.1",
   "file": "deprecated-1.3.1-py2.py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/deprecated-1.3.1-py2.py3-none-any.whl",
   "sha256": "cdc26a7a56b36b79d5a871ba1bcc0aa793f0d027d9f1a10e1753a1da087c4409"
  },
  {
   "name": "ocpsvg",
   "version": "0.7.0",
   "file": "ocpsvg-0.7.0-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/f1/a5/4143c35ee979c5decc985ba4621f50fae1ec6977adf8ab0429c2a74be668/ocpsvg-0.7.0-py3-none-any.whl",
   "sha256": "a476bb48b6b2e2d9f1f3a6356fde579373d681618b39a6ad9c99a808a0113997"
  },
  {
   "name": "svgelements",
   "version": "1.9.6",
   "file": "svgelements-1.9.6-py2.py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/48/2c/6c9bb53db56c8a12a736d2158a8b842a5993b96daabc29d90a098e840280/svgelements-1.9.6-py2.py3-none-any.whl",
   "sha256": "8a5cf2cc066d98e713d5b875b1d6e5eeb9b92e855e835ebd7caab2713ae1dcad"
  },
  {
   "name": "ocp-gordon",
   "version": "0.3.1",
   "file": "ocp_gordon-0.3.1-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/3e/dc/ffc8307cd048f4f1e28d95cff6fe694af74f2bae771af6da272701d9646a/ocp_gordon-0.3.1-py3-none-any.whl",
   "sha256": "5df14c38032dcca582ba788e53f8d2e8b39a646a5ea786a0309e8494b3061a81"
  },
  {
   "name": "svgpathtools",
   "version": "1.8.0",
   "file": "svgpathtools-1.8.0-py2.py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/1e/a3/bc588e2dd19274f715e95a89f5998098d8fb9301349e2545a84b1042df5e/svgpathtools-1.8.0-py2.py3-none-any.whl",
   "sha256": "783f6d32b37e1d6090fb31d56e6925909682b24ed50c361119a732d1a2c646f2"
  },
  {
   "name": "svgwrite",
   "version": "1.4.3",
   "file": "svgwrite-1.4.3-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/svgwrite-1.4.3-py3-none-any.whl",
   "sha256": "fbec722bfda91219740504a41643bc6c50844e40539a679c0c755e571c7403d5"
  },
  {
   "name": "anytree",
   "version": "2.13.0",
   "file": "anytree-2.13.0-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/7b/98/f6aa7fe0783e42be3093d8ef1b0ecdc22c34c0d69640dfb37f56925cb141/anytree-2.13.0-py3-none-any.whl",
   "sha256": "4cbcf10df36b1f1cba131b7e487ff3edafc9d6e932a3c70071b5b768bab901ff"
  },
  {
   "name": "ezdxf",
   "version": "1.4.5",
   "file": "ezdxf-1.4.5-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/fb/d7/9f420747a1edf562cabff228f8d1f7a16530ad021ea6f84c775ca15dec9b/ezdxf-1.4.5-py3-none-any.whl",
   "sha256": "70a79ec7d40990f60453e3c87ffe9f668907ee061cf6f4c0a3794d032ec2b40e"
  },
  {
   "name": "trianglesolver",
   "version": "1.2",
   "file": "trianglesolver-1.2-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/ff/8e/43d45cf3e18e3f455e4b5ab333a7c27b8e38c4e535f7346b7148ce08eb65/trianglesolver-1.2-py3-none-any.whl",
   "sha256": "aa0903c3708b4e2b496f06d490cae72c6ff6274b00d1edce420fcfa3b2b76682"
  },
  {
   "name": "webcolors",
   "version": "24.8.0",
   "file": "webcolors-24.8.0-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/f0/33/12020ba99beaff91682b28dc0bbf0345bbc3244a4afbae7644e4fa348f23/webcolors-24.8.0-py3-none-any.whl",
   "sha256": "fc4c3b59358ada164552084a8ebee637c221e4059267d0f8325b3b560f6c7f0a"
  },
  {
   "name": "charset-normalizer",
   "version": "3.4.7",
   "file": "charset_normalizer-3.4.7-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/charset_normalizer-3.4.7-py3-none-any.whl",
   "sha256": "9e437ef92fa51f06eedeb1ef092c0a887bd24fe0d40b1e900191117ce1653121"
  },
  {
   "name": "idna",
   "version": "3.11",
   "file": "idna-3.11-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/idna-3.11-py3-none-any.whl",
   "sha256": "1619419bc899f07c7a608a12e8238e5e0bc15bb25fec90cfe20a86bb849ba0d8"
  },
  {
   "name": "urllib3",
   "version": "2.6.3",
   "file": "urllib3-2.6.3-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/urllib3-2.6.3-py3-none-any.whl",
   "sha256": "86b7c1af060597b115bcde5e36798039ca50b221afe14aa03d3437ac09b02a75"
  },
  {
   "name": "certifi",
   "version": "2026.4.22",
   "file": "certifi-2026.4.22-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/certifi-2026.4.22-py3-none-any.whl",
   "sha256": "c2c0091986db798df5fd84582d289496f31244a898ec032b7015278c2d82c80c"
  },
  {
   "name": "asttokens",
   "version": "3.0.1",
   "file": "asttokens-3.0.1-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/asttokens-3.0.1-py3-none-any.whl",
   "sha256": "c69b99c67d1871f8f80232ca5d0cb5eafbf7e69a946e7981e8f24b31370e2675"
  },
  {
   "name": "decorator",
   "version": "5.2.1",
   "file": "decorator-5.2.1-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/decorator-5.2.1-py3-none-any.whl",
   "sha256": "da941fd8a421e3e0d0d8b4efa5ec775d63ba553c7262de9fd40ddabee659f547"
  },
  {
   "name": "executing",
   "version": "2.2.1",
   "file": "executing-2.2.1-py2.py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/executing-2.2.1-py2.py3-none-any.whl",
   "sha256": "cc5b8219eca44e13f8ca2011d6a8f98d9a57ec75bdcadf1c56e4b779e5f69436"
  },
  {
   "name": "matplotlib-inline",
   "version": "0.2.1",
   "file": "matplotlib_inline-0.2.1-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/matplotlib_inline-0.2.1-py3-none-any.whl",
   "sha256": "2b749891f370a4d6830108b2e21d0e1b929685723c419e288def2ea1dc76428e"
  },
  {
   "name": "prompt-toolkit",
   "version": "3.0.52",
   "file": "prompt_toolkit-3.0.52-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/prompt_toolkit-3.0.52-py3-none-any.whl",
   "sha256": "0ba08e03583dacc94338b608a88ee95e83ef1c9d4ec1403127a06e80d7a01970"
  },
  {
   "name": "pure-eval",
   "version": "0.2.3",
   "file": "pure_eval-0.2.3-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pure_eval-0.2.3-py3-none-any.whl",
   "sha256": "8a302142ea19084d879dd4b411552eb06cd25b37eaa0d4cc46c45ca49c3d1eea"
  },
  {
   "name": "pygments",
   "version": "2.20.0",
   "file": "pygments-2.20.0-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pygments-2.20.0-py3-none-any.whl",
   "sha256": "6e0fd0e83d3e725a668aa73110112ffe67e59feb4516eeff3a0b8c12a236462f"
  },
  {
   "name": "six",
   "version": "1.17.0",
   "file": "six-1.17.0-py2.py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/six-1.17.0-py2.py3-none-any.whl",
   "sha256": "228c50f73aa7addf2c2ccf2979c256802a59ab69cad8152b31b9443cc8140f42"
  },
  {
   "name": "stack-data",
   "version": "0.6.3",
   "file": "stack_data-0.6.3-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/stack_data-0.6.3-py3-none-any.whl",
   "sha256": "b28e173d32b19041387f7bd3865b2dec8e100c1237f009f402d3549fecbba864"
  },
  {
   "name": "traitlets",
   "version": "5.14.3",
   "file": "traitlets-5.14.3-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/traitlets-5.14.3-py3-none-any.whl",
   "sha256": "9c58da4647924c8f1bb932c64c8a506b309c47115d97668241ea4734125eb320"
  },
  {
   "name": "wcwidth",
   "version": "0.6.0",
   "file": "wcwidth-0.6.0-py3-none-any.whl",
   "url": "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/wcwidth-0.6.0-py3-none-any.whl",
   "sha256": "ae04c5081c1920e605e9d8b7dffc368a35d8de9b698468819d52e4994a883b76"
  },
  {
   "name": "cadquery-ocp-novtk-OCP.wasm",
   "version": "8.0.1.1.post202609241841",
   "file": "cadquery_ocp_novtk_ocp_wasm-8.0.1.1.post202609241841-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "url": "https://files.pythonhosted.org/packages/0b/84/74f748a3232155a19f09c74cdf7f19cb07623542c48c01a8d06b4f98c836/cadquery_ocp_novtk_ocp_wasm-8.0.1.1.post202609241841-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "sha256": "1bc957b6574c8a62a5fb33f03d054af41febbeb809a89bd08b045b17ec3e90d5"
  },
  {
   "name": "lib3mf-OCP.wasm",
   "version": "2.5.0.post202609241713",
   "file": "lib3mf_ocp_wasm-2.5.0.post202609241713-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "url": "https://files.pythonhosted.org/packages/ff/dd/7c2d59e69c65810627dc1aae48ebf9be3f34c189e74c4a30e44f0bcb3c57/lib3mf_ocp_wasm-2.5.0.post202609241713-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
   "sha256": "d87c7350ee72f1f2ecdd61e1fcd5c4310258c531847c6f77dec85a13fbf7120e"
  },
  {
   "name": "typing-extensions",
   "version": "4.16.0",
   "file": "typing_extensions-4.16.0-py3-none-any.whl",
   "url": "https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl",
   "sha256": "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8"
  }
 ]
}
