from rest_framework import serializers


class RoutePlanRequestSerializer(serializers.Serializer):
    start = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        help_text="Start location within the USA, e.g. 'Chicago, IL' or a street address.",
    )
    finish = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        help_text="Finish location within the USA.",
    )

    def validate_start(self, value):
        if not value.strip():
            raise serializers.ValidationError("start must not be blank.")
        return value

    def validate_finish(self, value):
        if not value.strip():
            raise serializers.ValidationError("finish must not be blank.")
        return value
