{ pkgs, variant }:
assert builtins.elem variant [ "slim" "full" ];
assert pkgs.stdenv.hostPlatform.system == "x86_64-linux";
let
  inherit (pkgs) lib;
  project = (builtins.fromTOML (builtins.readFile ./pyproject.toml)).project;
  python = pkgs.python314;
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./pyproject.toml
      (lib.fileset.fileFilter (file: file.hasExt "py") ./src/anydocte)
    ];
  };
  pdf-inspector = pkgs.callPackage ./nix/pdf-inspector {
    python3Packages = python.pkgs;
  };
  ocr = if variant == "full" then pkgs.tesseract else
    pkgs.tesseract.override { enableLanguages = [ "eng" "ukr" "rus" ]; };
  # Nixpkgs patches pytesseract with an absolute executable path. Override
  # that too, or slim pulls in all languages even with TESSDATA_PREFIX set.
  pytesseract = if variant == "full" then python.pkgs.pytesseract else
    (python.pkgs.pytesseract.override { tesseract = ocr; }).overridePythonAttrs (_: {
      # Upstream tests use French and orientation detection, not shipped in slim.
      preCheck = ''
        export TESSDATA_PREFIX=${pkgs.tesseract}/share/tessdata
      '';
    });
  app = python.pkgs.buildPythonPackage {
    pname = project.name;
    inherit (project) version;
    inherit src;
    pyproject = true;
    build-system = [ python.pkgs.setuptools ];
    dependencies = with python.pkgs; [
      fastapi uvicorn firecrawl-anydoc pdf2image pillow python-magic pdf-inspector
      pytesseract
    ] ++ python.pkgs.uvicorn.optional-dependencies.standard;
    postInstallCheck = ''
      PYTHONPATH="$out/${python.sitePackages}''${PYTHONPATH:+:$PYTHONPATH}" \
        ${python.interpreter} -c 'import anydocte; assert anydocte.__version__ == "${project.version}"'
    '';
    pythonImportsCheck = [ "anydocte" "anydocte.app" "anydocte.extractors" ];
  };
  pythonEnv = python.withPackages (_: [ app ]);
in pkgs.dockerTools.buildLayeredImage {
  name = "anydocte";
  tag = "${project.version}-${variant}";
  maxLayers = 16;
  contents = [ pythonEnv ocr pkgs.poppler-utils ];
  extraCommands = ''
    mkdir -p tmp
    chmod 1777 tmp
  '';
  config = {
    Entrypoint = [ "${pythonEnv}/bin/python" "-m" "anydocte" ];
    ExposedPorts = { "5005/tcp" = {}; };
    Env = [
      "PATH=/bin"
      "PYTHONDONTWRITEBYTECODE=1"
      "HOME=/tmp"
      "HOST=0.0.0.0"
      "PORT=5005"
      "MAX_WORKERS=4"
      "TESSERACT_CUSTOM_CONFIG=-l eng+ukr+rus --oem 1 --psm 3"
      "PDF_DPI=200"
      "TESSDATA_PREFIX=${ocr}/share/tessdata"
    ];
  };
}
