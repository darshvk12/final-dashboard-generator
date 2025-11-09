import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '@/context/AuthContext';
import {
  NavigationMenu,
  NavigationMenuContent,
  NavigationMenuItem,
  NavigationMenuLink,
  NavigationMenuList,
  NavigationMenuTrigger,
} from '@/components/ui/navigation-menu';
import { Button } from '@/components/ui/button';
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import { BarChart3, Upload, Database, LogOut } from 'lucide-react';

const Navbar = () => {
  const navigate = useNavigate();
  const { user, logout } = useAuth();

  const handleLogout = () => {
    logout();
    navigate('/');
  };

  return (
    <nav className="w-full bg-white shadow-sm border-b">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between h-16 items-center">
          {/* Logo */}
          <div className="flex-shrink-0 flex items-center space-x-2">
            <svg className="w-8 h-8 text-primary" viewBox="0 0 24 24" fill="currentColor">
              <path d="M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z"/>
            </svg>
            <h1 
              className="text-xl font-bold cursor-pointer"
              onClick={() => navigate('/dashboard')}
            >
              DashGen AI
            </h1>
          </div>

          {/* Navigation */}
          <div className="flex items-center space-x-4">
            <NavigationMenu>
              <NavigationMenuList>
                <NavigationMenuItem>
                  <NavigationMenuTrigger>Menu</NavigationMenuTrigger>
                  <NavigationMenuContent>
                    <div className="grid gap-3 p-4 w-[400px]">
                      <NavigationMenuLink
                        className="cursor-pointer flex items-center space-x-2 p-2 hover:bg-gray-100 rounded-md"
                        onClick={() => navigate('/upload')}
                      >
                        <Upload className="w-5 h-5" />
                        <div>
                          <div className="font-medium">Upload Data</div>
                          <p className="text-sm text-gray-500">Import your datasets for analysis</p>
                        </div>
                      </NavigationMenuLink>
                      <NavigationMenuLink
                        className="cursor-pointer flex items-center space-x-2 p-2 hover:bg-gray-100 rounded-md"
                        onClick={() => navigate('/datasets')}
                      >
                        <Database className="w-5 h-5" />
                        <div>
                          <div className="font-medium">My Datasets</div>
                          <p className="text-sm text-gray-500">View and manage your data</p>
                        </div>
                      </NavigationMenuLink>
                      <NavigationMenuLink
                        className="cursor-pointer flex items-center space-x-2 p-2 hover:bg-gray-100 rounded-md"
                        onClick={() => navigate('/analytics')}
                      >
                        <BarChart3 className="w-5 h-5" />
                        <div>
                          <div className="font-medium">Analytics</div>
                          <p className="text-sm text-gray-500">Explore insights and visualizations</p>
                        </div>
                      </NavigationMenuLink>
                    </div>
                  </NavigationMenuContent>
                </NavigationMenuItem>
              </NavigationMenuList>
            </NavigationMenu>

            {/* User Menu */}
            <div className="flex items-center space-x-4">
              <Avatar>
                <AvatarImage src={user?.avatar} />
                <AvatarFallback>{user?.name?.charAt(0)}</AvatarFallback>
              </Avatar>
              <Button
                variant="ghost"
                size="icon"
                onClick={handleLogout}
                className="text-gray-600 hover:text-gray-900"
              >
                <LogOut className="w-5 h-5" />
              </Button>
            </div>
          </div>
        </div>
      </div>
    </nav>
  );
};

export default Navbar;