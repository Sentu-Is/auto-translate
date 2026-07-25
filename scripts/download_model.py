from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Descarga MarianMT y su tokenizer para uso local."
    )
    parser.add_argument(
        "--model",
        default="Helsinki-NLP/opus-mt-es-en",
        help="Identificador de Hugging Face",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Opcional: guarda una copia autocontenida en este directorio",
    )
    args = parser.parse_args()

    try:
        from transformers import AutoTokenizer, MarianMTModel
    except ImportError as exc:
        raise SystemExit(
            "Faltan dependencias. Activa el entorno e instala requirements.txt."
        ) from exc

    print(f"Descargando tokenizer: {args.model}")
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    print(f"Descargando modelo: {args.model}")
    model = MarianMTModel.from_pretrained(args.model)
    if args.output:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        tokenizer.save_pretrained(output)
        model.save_pretrained(output)
        print(f"Modelo guardado en: {output}")
    else:
        print("Modelo disponible en la caché local de Hugging Face.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
