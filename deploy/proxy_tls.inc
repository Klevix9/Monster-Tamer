# Edge -> gateway is HTTPS, and the gateway's certificate is checked against our CA.
proxy_ssl_verify              on;
proxy_ssl_trusted_certificate /certs/ca.crt;
proxy_ssl_name                gateway;
proxy_ssl_server_name         on;
proxy_ssl_protocols           TLSv1.2 TLSv1.3;
proxy_set_header Host            $host;
proxy_set_header X-Real-IP       $remote_addr;
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto https;
