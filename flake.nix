{
  inputs.nixpkgs.url = "nixpkgs";
  outputs = { self, nixpkgs }: let
    pkgs = nixpkgs.legacyPackages.x86_64-linux;
  in {
    devShells.x86_64-linux.default = pkgs.mkShell {
      packages = with pkgs; [ uv python312 ffmpeg bun nodejs cmake ninja pkg-config git git-lfs sox libsndfile soxr portaudio pulseaudio pipewire ];
      shellHook = ''
        umask 077
        export LAB=$PWD HF_HOME=$PWD/private/hf HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1 DO_NOT_TRACK=1
        export UV_PYTHON=${pkgs.python312}/bin/python3.12 UV_HTTP_TIMEOUT=240 UV_PYTHON_DOWNLOADS=never
        export LD_LIBRARY_PATH=/run/opengl-driver/lib:${pkgs.lib.makeLibraryPath (with pkgs; [ stdenv.cc.cc.lib zlib libsndfile portaudio sox glib libGL alsa-lib ])}:$LD_LIBRARY_PATH
        export OMP_NUM_THREADS=4 TRITON_LIBCUDA_PATH=/run/opengl-driver/lib
        export LD_LIBRARY_PATH=$(printf '%s:' "$PWD"/.omni/lib/python*/site-packages/nvidia/*/lib)$LD_LIBRARY_PATH
      '';
    };
  };
}
