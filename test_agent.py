import requests
import os
from dotenv import load_dotenv

# Carrega a tua API Key do ficheiro .env
load_dotenv()
API_KEY = os.getenv("ABACUS_API_KEY")
# Substitui pelo URL que a Abacus te forneceu
DEPLOYMENT_URL = "https://13d4527771-8000.preview.abacusai.app/analyze"

def test_wealth_agent(query):
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {"query": query}

    print(f"🚀 Enviando pergunta: {query}...")
    
    try:
        response = requests.post(DEPLOYMENT_URL, json=payload, headers=headers)
        if response.status_status == 200:
            print("✅ Sucesso!")
            print("🤖 Resposta do Agente:", response.json().get("response"))
        else:
            print(f"❌ Erro {response.status_code}: {response.text}")
    except Exception as e:
        print(f"💥 Falha na conexão: {e}")

if __name__ == "__main__":
    # Teste com uma ação brasileira (Petrobras)
    test_wealth_agent("Vale a pena investir em PETR4.SA hoje?")