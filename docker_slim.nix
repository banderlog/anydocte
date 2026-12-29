{ pkgs ? import <nixpkgs> {} }:
import ./docker_image.nix { inherit pkgs; variant = "slim"; }
