{
  description = "GitHub リポジトリ群の branch / PR 単位の開発トレンドを図示するツール";

  inputs = {
    # sabas0ba/dotfiles と同じ revision に固定し、開発環境の store を共有する。
    nixpkgs.url = "github:NixOS/nixpkgs/597283ad8aa0b331c788e97c4c262d58877074ef"; # nixos-26.05
  };

  outputs =
    { self, nixpkgs }:
    let
      inherit (nixpkgs) lib;

      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "x86_64-darwin"
        "aarch64-darwin"
      ];
      forAllSystems = lib.genAttrs systems;

      # Python の版は .python-version を単一情報源とし、CI (actions/setup-python) と共有する。
      # nixpkgs 側の版が一致しない場合は評価を失敗させ、不整合に気付かないまま進むのを防ぐ。
      pythonVersion = lib.removeSuffix "\n" (builtins.readFile ./.python-version);
      pythonFor =
        pkgs:
        let
          python = pkgs.python314;
        in
        assert lib.assertMsg (
          python.version == pythonVersion
        ) "nixpkgs の python314 (${python.version}) が .python-version (${pythonVersion}) と一致しない";
        python;

      pkgsFor = system: nixpkgs.legacyPackages.${system};
    in
    {
      devShells = forAllSystems (
        system:
        let
          pkgs = pkgsFor system;
        in
        {
          default = pkgs.mkShellNoCC {
            name = "dev-trend";

            packages = [
              (pythonFor pkgs)
              pkgs.gnumake
              pkgs.git
              pkgs.nixfmt
              pkgs.shellcheck
              pkgs.shfmt
            ];

            env = {
              # 開発シェル内であることをスクリプトから判定するために使用する。
              DEV_TREND_ENV = "nix-develop";
              # ロケールによる挙動の差異を排除する。
              LC_ALL = "C.UTF-8";
            };

            shellHook = ''
              echo "dev-trend dev shell: Python ${pythonVersion}, ${system}"
              echo "  make help: 利用可能な操作の一覧"
            '';
          };
        }
      );

      # `nix flake check` は手元の検査 (make check) をサンドボックス内で再実行する。
      checks = forAllSystems (
        system:
        let
          pkgs = pkgsFor system;
        in
        {
          tests =
            pkgs.runCommand "dev-trend-check"
              {
                # テストはローカル clone の collector のために一時的な git リポジトリを作る。
                nativeBuildInputs = [
                  (pythonFor pkgs)
                  pkgs.gnumake
                  pkgs.git
                  pkgs.shellcheck
                ];
              }
              ''
                cp -r ${self} source
                chmod -R u+w source
                cd source
                make check
                touch "$out"
              '';
        }
      );

      formatter = forAllSystems (system: (pkgsFor system).nixfmt);
    };
}
