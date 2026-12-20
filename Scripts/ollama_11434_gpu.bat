@echo off
set OLLAMA_HOST=127.0.0.1:11434
set OLLAMA_IGPU_ENABLE=1
"%LOCALAPPDATA%\Programs\Ollama\ollama.exe" serve
