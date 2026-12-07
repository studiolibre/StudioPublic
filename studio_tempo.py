"""Formato único de duração em horas e minutos, usado em telas, relatórios e respostas: 9h08min, 45min.

A unidade min no fim faz o leitor de tela dizer "minutos". Horário do dia (08h30) não passa por aqui.
"""


def duracao(minutos) -> str:
    """Minutos em horas e minutos: 548 vira '9h08min'; menos de uma hora, '45min'."""
    m = int(round(minutos))
    return f"{m // 60}h{m % 60:02d}min" if m >= 60 else f"{m}min"
