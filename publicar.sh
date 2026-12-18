#!/usr/bin/env bash
# Prepara uma publicação: dependências, arquivos estáticos e banco.
# A hospedagem roda este arquivo a cada versão nova (ver render.yaml).
set -o errexit

pip install -r requirements-producao.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput

# Só no ambiente de demonstração: cria (ou atualiza) os acessos e os dados inventados.
if [ "${PS_DEMONSTRACAO:-0}" = "1" ]; then
    python manage.py semear
fi
