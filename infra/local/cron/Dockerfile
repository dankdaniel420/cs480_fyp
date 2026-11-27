FROM alpine:3.24
RUN apk add --no-cache curl bash tzdata
RUN mkdir -p /var/log && touch /var/log/cron.log
COPY crontab /etc/crontabs/root
RUN chmod 0600 /etc/crontabs/root
CMD ["crond", "-f", "-l", "2"]
