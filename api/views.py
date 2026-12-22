from django.http import JsonResponse, Http404
from rest_framework.decorators import api_view
from rest_framework.views import APIView
from rest_framework import mixins
from rest_framework import generics
from .models import Task
from .serializers import TaskSerializer, UserSerializer
from rest_framework.response import Response
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.authentication import TokenAuthentication, SessionAuthentication
from rest_framework.permissions import IsAdminUser
from rest_framework import viewsets
from django.shortcuts import get_object_or_404
from api import serializers
from .permisions import IsSuperUserOrReadOnly, IsUserTask
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from api import permisions
from rest_framework.exceptions import AuthenticationFailed


@api_view(["GET"])
def health_check(request):
    """Lightweight health endpoint for deployment and local smoke checks."""
    return Response({"status": "ok", "service": "enterprise-integration-api"})


# we nead python -m pip install django-cors-headers for front and back cominucate
# INSTALLED_APPS = ["corsheaders"]


class MyTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # Add custom claims
        token["username"] = user.username
        # ...

        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        # Preserve admin-only intent for this project's JWT issuance.
        if not (self.user and self.user.is_staff):
            raise AuthenticationFailed("Admin privileges are required to obtain a token.")
        return data


class MyTokenObtainPairView(TokenObtainPairView):
    serializer_class = MyTokenObtainPairSerializer
    # Uses default authentication/permission behavior; admin check is enforced in serializer.


# Using generic class-bassed views


class TaskList(generics.ListCreateAPIView):
    queryset = Task.objects.all()
    serializer_class = TaskSerializer
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsSuperUserOrReadOnly]


class TaskDetail(generics.RetrieveUpdateDestroyAPIView):
    queryset = Task.objects.all()
    serializer_class = TaskSerializer
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsUserTask]


@api_view(["POST"])
def Registraion(request):
    if request.method == "POST":
        serializer = UserSerializer(data=request.data)
        data = {}
        if serializer.is_valid():
            user = serializer.save()
            data["massage"] = "Registeraion Was Successfull!"
            data["token"] = Token.objects.get(user=user).key
            return Response(data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# Using viewset


class TaskViewset(viewsets.ViewSet):
    def list(self, request):
        queryset = Task.objects.all()
        serializer = TaskSerializer(queryset, many=True)
        return Response(serializer.data)

    def create(self, request):
        serializer = TaskSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def retrieve(self, request, pk=None):
        queryset = Task.objects.all()
        task = get_object_or_404(queryset, pk=pk)
        serializer = TaskSerializer(task)
        return Response(serializer.data)
